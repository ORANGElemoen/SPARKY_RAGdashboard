"""Hands-on experiments: like lessons, but no quiz; questions in between are answered as usual."""
import asyncio

import pytest

from core.repositories.lesson_repository import LessonRepository
from core.services import simple_rag_service as rag
from core.services.experiment_sheets import parse_experiment_sheet
from core.services.lesson_service import LessonService

S = rag.load_language_strings()
E = {**S, **{"lesson_" + k[len("experiment_"):]: v for k, v in S.items() if k.startswith("experiment_")}}

LEMON = {
    "title": "Lemon Battery", "topic": "Electricity", "kind": "experiment", "available": True,
    "levels": ["easy", "intermediate", "advanced"], "source_document_id": 3,
    "content": {
        "hook": "Make a battery from lemons that lights a small LED.",
        "materials": ["3 lemons", "3 copper coins", "1 small red LED"],
        "steps": ["Roll each lemon on the table.", "Push a coin and a nail into each lemon."],
        "expect": "The LED glows faintly in a dark room.",
        "safety": "Never connect your lemon battery to a wall plug socket.",
        "recap": "Two different metals and the juice make a current.",
    },
}
CIRCUIT = {**LEMON, "title": "Paper Circuit", "content": {**LEMON["content"], "hook": "Draw a circuit."}}
BEANS = {**LEMON, "title": "Beans in a Jar", "topic": "Biology", "source_document_id": 1,
         "content": {**LEMON["content"], "hook": "Watch a bean grow roots."}}
SPIDER_LESSON = {"title": "Spider Legs", "topic": "Biology", "kind": "lesson", "available": True,
                 "levels": ["easy", "intermediate", "advanced"],
                 "content": {"hook": "Spiders are not insects.", "steps": ["Count the legs."],
                             "quiz": [{"question": "How many legs?", "answer": "8", "why": ""}]}}


class Picker:
    """Stands in for the model's quick 'which one did the child choose?' check."""
    def generate_answer(self, query, **kwargs):
        return "0"


@pytest.fixture
def svc(tmp_path):
    repo = LessonRepository(str(tmp_path / "lessons.db"))
    for item in (LEMON, CIRCUIT, BEANS, SPIDER_LESSON):
        asyncio.run(repo.save_lesson(item))
    return LessonService(repo, Picker(), grade_loader=lambda: "")


def say(service, text, session="board"):
    return asyncio.run(service.handle(text, session))


def test_a_whole_experiment(svc):
    subjects = say(svc, "Hey Sparky, is there an experiment we can do?").reply
    assert subjects == E["lesson_offer_categories"].format(categories="Biology and Electricity")
    listed = say(svc, "I would like to do one in electricity").reply
    assert listed == E["lesson_offer_many"].format(count=2, titles="Lemon Battery and Paper Circuit")
    intro = say(svc, "The lemon battery one").reply
    assert "Make a battery from lemons" in intro and "3 lemons, 3 copper coins and 1 small red LED" in intro
    assert "wall plug socket" in intro and intro.endswith(E["lesson_ready"])

    assert "Roll each lemon" in say(svc, "Okay, we can start the experiment").reply
    question = say(svc, "Why is my LED not lighting up?")
    assert not question.reply and question.after == E["lesson_after_question"]   # answered as usual
    assert question.source_document_id == 3                                       # from the lemon sheet first
    last = say(svc, "next").reply
    assert "Push a coin" in last and E["lesson_last_step_prompt"] in last
    end = say(svc, "done").reply
    assert end.startswith("The LED glows faintly in a dark room. Two different metals")   # no quiz
    assert "Well done for finishing the experiment" in end
    assert say(svc, "Why is the sky blue?") is None                               # back to normal Sparky


def test_going_back_and_saying_no(svc):
    say(svc, "Can we do an experiment?")
    say(svc, "electricity")
    say(svc, "lemon battery")
    back = say(svc, "No, can we go back?").reply                  # chosen but not started: back to its list
    assert back == E["lesson_offer_many"].format(count=2, titles="Lemon Battery and Paper Circuit")
    say(svc, "lemon battery")
    subjects = say(svc, "go back to the subjects").reply
    assert subjects == E["lesson_offer_categories"].format(categories="Biology and Electricity")
    no = say(svc, "No, I don't want to do an experiment or a lesson right now").reply
    assert no == E["lesson_not_now"]
    assert say(svc, "Why is the sky blue?") is None


def test_going_back_from_the_only_one_in_a_subject(svc):
    say(svc, "Can we do an experiment?")
    say(svc, "biology")
    say(svc, "beans")
    back = say(svc, "Can we go back?").reply                     # its list would only offer it again
    assert back == E["lesson_offer_categories"].format(categories="Biology and Electricity")


def test_dont_know_is_not_a_no(svc):
    say(svc, "Is there an experiment we can do?")
    reply = say(svc, "I don't know, which ones are there?").reply
    assert reply == E["lesson_which_category"].format(categories="Biology and Electricity")


def test_lessons_and_experiments_stay_apart(svc):
    assert "Electricity" not in say(svc, "What lessons can I do?", "a").reply
    assert say(svc, "I did an experiment at school today", "b") is None   # telling, not asking


SHEET = """SPARKY'S SCIENCE EXPERIMENTS
Lemon Batt ery: Electr icity fr om Fr uit
Physical Science (electricity) . Ages 8+ . 45 minutes
Make a battery from lemons that lights a small LED.
Safety fir st
Sparky always says:  Never connect your lemon battery to a wall plug socket!
An adult must help - nails are sharp.
You need
3 lemons
1 small red LED
Steps
1. Roll each lemon.
2. Clip the copper to the LED's long leg (+), and the nail to the
short leg (-).
3. Switch off the lights and look closely: the LED glows faintly!
If it doesn 't work, try these in or der
1. Turn the LED round.
Why it w orks
The zinc gives away electrons. K eep the metals apart.
Did y ou know?  A torch battery works the same way."""


def test_reading_an_experiment_sheet():
    e = parse_experiment_sheet(SHEET, "Sparky Experiment 03 - Lemon Battery - Copy.pdf")
    assert e["title"] == "Lemon Battery" and e["topic"] == "Electricity" and e["kind"] == "experiment"
    c = e["content"]
    assert c["materials"] == ["3 lemons", "1 small red LED"]
    assert c["steps"][1] == "Clip the copper to the LED's long leg (the plus side), and the nail to the short leg (the minus side)."
    assert c["expect"] == "You should see this: the LED glows faintly!"
    assert c["safety"].startswith("Never connect") and "nails are sharp" in c["safety"]
    assert "Keep the metals apart" in c["recap"] and "torch" not in c["recap"]
    assert parse_experiment_sheet("Just some notes about plants.", "notes.pdf") is None


# ---- replayed from a real practice run (24 Nov 2026): mishearings and unclear replies

def start_lemon(svc):
    say(svc, "Can we do an experiment?")
    say(svc, "electricity")
    say(svc, "lemon battery")


def test_a_misheard_start_is_asked_again_not_answered(svc):
    start_lemon(svc)
    assert say(svc, "stout").reply == E["lesson_not_caught_ready"]     # was answered: "Stout is a drink..."
    assert "Roll each lemon" in say(svc, "Let's begin").reply           # was answered as a question


def test_stopping_and_moving_on_in_longer_sentences(svc):
    start_lemon(svc)
    say(svc, "start")
    assert "Push a coin" in say(svc, "We can go to the next step.").reply
    assert say(svc, "We can stop the experiment").reply == E["lesson_stopped"]


def test_end_on_its_own_is_not_stop(svc):
    start_lemon(svc)
    say(svc, "start")
    assert "Push a coin" in say(svc, "The end sinks next").reply        # misheard "the egg sinks, next"


def test_one_word_during_steps(svc):
    start_lemon(svc)
    say(svc, "start")
    assert say(svc, "stout").reply == E["lesson_not_caught"]
    assert say(svc, "Why?").after == E["lesson_after_question"]         # a one-word question is still answered


def test_thanks_does_not_start_a_lesson(svc):
    assert say(svc, "No, it's okay. Thank you for the lesson") is None
    assert say(svc, "lesson please").reply.startswith("I have")


def test_saying_no_thanks_or_asking_a_question_leaves_the_list(svc):
    say(svc, "Can we do a lesson?")
    assert say(svc, "Nothing for now. Thank you").reply == S["lesson_not_now"]
    say(svc, "Can we do an experiment?")
    assert say(svc, "Sparky, why is the sky blue?") is None             # was taken as picking a subject
    assert say(svc, "Tell me about rainbows") is None                   # no list open any more


def test_asking_for_experiments_inside_a_lesson_switches_over(svc):
    say(svc, "Can we do a lesson?")
    say(svc, "spider legs")                                             # a lesson chosen, not started
    menu = say(svc, "Do you have any experiments on forces?").reply     # was answered inside the lesson
    assert menu == E["lesson_offer_categories"].format(categories="Biology and Electricity")
    assert "Make a battery" in say(svc, "lemon battery").reply


def test_start_the_experiment_still_starts_it(svc):
    start_lemon(svc)
    assert "Roll each lemon" in say(svc, "Can we start the experiment?").reply


# ---- leaving in the middle, in a full sentence (practice run 25 Nov 2026)

def test_leaving_a_lesson_or_experiment_in_a_sentence(svc):
    for sentence in ("I don't want to do this experiment any more", "Can I leave the experiment?",
                     "No more experiment", "skip this experiment"):
        start_lemon(svc)
        say(svc, "start")
        assert say(svc, sentence).reply == E["lesson_stopped"], sentence
        assert say(svc, "Why is the sky blue?") is None                 # free questions again


def test_wanting_to_go_on_is_not_leaving(svc):
    start_lemon(svc)
    assert "Roll each lemon" in say(svc, "Why don't we start the experiment now?").reply
    question = say(svc, "Why does the lemon need a nail?")
    assert question.after == E["lesson_after_question"]                  # still in the experiment
