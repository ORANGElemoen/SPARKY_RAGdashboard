# Sparky quick-start guide (for teachers)

You need: the Sparky laptop, Sparky, its USB cable and charger, and a phone. No internet is needed.
Allow about 15 minutes the first time.

**Easiest way:** after step 1, open **http://127.0.0.1:8001/admin/quick-start/view** on the laptop
(or click **Set Up a Sparky** on the admin page). It walks through the same steps, shows the exact
server address and device key to type, and turns each step green when it is working.

## 1. Start the laptop side (2 minutes)

1. On the Sparky laptop, double-click **Start Sparky** (`scripts\start_sparky_server.bat`).
2. Wait until the window says the server is running. The laptop now makes its own Wi-Fi network
   (its *hotspot*). Its name and password are in **Settings > Network & internet > Mobile hotspot**.

## 2. Get Sparky's key (2 minutes)

1. On the laptop, open the browser and go to **http://127.0.0.1:8001/admin/devices/view**.
2. Type a name for this Sparky (for example "Grade 4 - Sparky 1") and click **Register device**.
3. Leave this page open: you will copy the **device key** it shows in step 3.

## 3. Connect Sparky (5 minutes)

1. Plug Sparky into the charger. Its face lights up.
2. A new Sparky says it is looking for a network and shows its Wi-Fi face. (To set up a Sparky again later,
   hold the blue button while plugging it in, or press the button 5 times quickly.)
3. On your phone, open the Wi-Fi settings and join **Sparky Setup**. The password is **sparky123**.
4. A **Sparky Setup** page opens on the phone. If it doesn't, open the browser and go to
   **192.168.4.1**.
5. Tap **Configure WiFi** and fill in:
   - **Network:** the laptop's hotspot name from step 1, and its password.
   - **Local server address:** `http://192.168.137.1:8001`
   - **Device key:** the key from step 2.
   - Leave **Internet address** and **Class Code** as they are.
6. Tap **Save**. Sparky restarts, joins the laptop's network and shows a happy face.
   You only do this once: Sparky remembers it, even after being unplugged.

## 4. Ask Sparky a question (1 minute)

1. **Hold** the blue button on Sparky's head.
2. Ask a question, for example *"Why is the sky blue?"*
3. **Let go**. Sparky thinks for a few seconds, then answers out loud.

Sparky's faces: **listening** while you hold the button, **thinking** while it works out the answer,
**talking** while it speaks. An **error face** and a spoken message that it can't reach its server mean
the laptop is off or Sparky is out of range: check step 1.

## If something goes wrong

| What you see | What to do |
|---|---|
| Sparky keeps looking for a network | Repeat step 3; check the hotspot password. |
| The setup page doesn't open | Go to **192.168.4.1** in the phone's browser. |
| Sparky says it can't reach its server | Check the laptop window from step 1 is still open and the hotspot is on. |
| Sparky doesn't answer at all | Hold the button for the whole question, and let go when you finish. |
