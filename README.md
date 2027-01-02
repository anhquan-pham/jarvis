# J.A.R.V.I.S

A personal AI assistant with a holographic web interface, running on your own PC.

## Features
- Text and voice chat with a local model (LM Studio), with optional Groq or Gemini
- Opens apps and websites, and searches the web
- Reads and edits files, runs commands and controls a browser, with approval
- Lists upcoming deadlines from a D2L calendar
- Live CPU, GPU and memory readings

Built with Python, FastAPI, SQLite and plain HTML, CSS and JavaScript.

## Setup (Windows PowerShell, Python 3.11 or newer)

    py -m venv .venv
    .\.venv\Scripts\python -m pip install -r requirements.txt
    copy .env.example .env
    copy config\folders.example.json config\folders.json

1. In LM Studio, load a chat model (context length 16000 or more) and start the local server.
2. Edit `.env` (cloud keys and calendar link, all optional) and `config/folders.json` (folders JARVIS may use, outside this project, with doubled backslashes).
3. Double-click `start.bat`. It creates `.venv` if needed, installs `requirements.txt` and starts JARVIS. Open the private link it prints.

## Using it
| To | Do this |
|---|---|
| Switch model | Type `/models` to pick one, or `/local`, `/groq`, `/gemini` |
| Talk | Click the voice button, pause to send, click again to stop |
| Interrupt by voice | Talk over the reply, then give your command. Headphones work best. If JARVIS interrupts itself, raise `BARGE_LEVEL` in `frontend/app.js` |
| Steps in an app | "Open File Explorer, go to D drive, then the jarvis folder", "Open LM Studio, go to the library and load a model" |
| Close an app | "close Discord", then approve |
| Approve | Press Enter, click, or in voice mode say "approve" or "reject" |
| Ask about your screen | "What's on my screen?" or "Explain this error". Takes one screenshot of the main screen. Needs a vision model, or Gemini |
| Assignment alerts | With `D2L_CALENDAR_URL` set, JARVIS tracks your deadlines and messages you on Discord through Hermes about 6 hours before one is due. Say "I finished lab 2" to drop it, or "send a test reminder" to check Hermes. The PC and backend must be on |
| Wake word | Click **WAKE OFF** once to turn it on, then say "Hey Jarvis". Voice mode starts, and JARVIS opens in the browser if the page is closed. Turns off again after about 16 quiet seconds. Sound is checked on this PC only. If it wakes by itself or misses you, change `THRESHOLD` in `backend/wake.py` (0.7; higher is stricter). The backend must be running. The desktop widget answers instead when it is open: its logo spins faster and glows while listening, and the chat stays closed unless something needs your approval |
| Stop voice mode | Say "stop" or "stop listening". While JARVIS is talking, the first "stop" may only cut it off; say it again |
| Camera and widget by voice | "Turn on my camera", "turn off the camera", "open the widget" (in the web page), "open the web interface" (in the widget or by asking JARVIS) |
| Move a window to another monitor | Camera on, hold up one open hand (all five fingers), then swipe left or right. Make a fist before lowering your hand |
| Maximize or minimize a window | Same open hand: swipe up to maximize, down to minimize |
| YouTube full screen on or off | Both palms to the camera, index tips touching and thumb tips touching (a diamond), then pull your hands apart. YouTube must be the window in front |
| Click and drag | Pinch thumb and index tips to grab, move your hand, open your fingers to drop. Point first to put the cursor on the thing |
| Switch window (Alt + Tab) | Hold up index and pinky (horns) for half a second. Move your hand left or right to choose, then make a fist or lower your hand |
| Close a window (Alt + F4) | Camera on, clap your hands once |
| Play or pause | Camera on, hold a thumbs up for about a second. Lower the hand before the next one |
| Morning briefing | Say or type "good morning": deadlines and reminders for the next 7 days and your newest unread email |
| Ask about your courses | "What does the CPRG305 outline say about late labs?" Searches the PDF, Word and text files in `D:/IT/SAIT` (or `COURSE_FOLDER`). Read-only. Scanned PDFs have no text to search. A cloud model asks before file text is sent |
| Study mode | Say or type "study mode" to open D2L and VS Code. D2L's address comes from your calendar link, or set `D2L_URL` in `.env`. If the Chrome extension does not answer, your default browser opens it |
| Night routine | Say or type "good night". The PC turns off 2 minutes later. Say "cancel shutdown" or press Ctrl + Shift + Left Alt to stop it. The backend must stay running |
| Set a reminder | "Remind me Friday at 3pm to call the bank", then "list my reminders" or "cancel the bank reminder". Sent to Discord through Hermes while JARVIS is running |
| See what JARVIS did | Click **HISTORY** next to the activity stream: the last 100 actions with time and result |
| Change how JARVIS answers | Open the chat panel, click INSTRUCTIONS, type and save |
| Add an app | Edit `config/apps.json` |
| Stop a reply | In voice mode, just talk. Or click ■, press Esc, or send a new message |
| Show or hide chat | Tab on the right edge, or Ctrl+K |
| Let JARVIS use a website | Say "use your browser". Otherwise sites open in your browser |
| Sign in for browser control | Run `browser_login.py`, sign in, close that window |

## Start with Windows (optional)

    .\.venv\Scripts\python autostart.py on
    .\.venv\Scripts\python open_jarvis.py

`autostart.py off` turns it off. To stop a hidden JARVIS, end `pythonw.exe` in Task Manager. Messages go to `data/jarvis.log`. LM Studio must be running for local chat.

## Desktop widget (optional)

    .\.venv\Scripts\python widget.py shortcut

Double-click **JARVIS** on the desktop. Click the floating logo to chat, drag it to move, scroll over it to resize, drag the chat's bottom-left corner to resize the chat, right-click to quit. Click the small reactor in the chat to turn voice mode on or off: talk, hear the reply, and talk over it to interrupt. Approvals can be clicked, approved with Enter, or answered by voice. If the speakers interrupt JARVIS on their own, right-click the logo and lower **Interrupt sensitivity**. The widget keeps its own conversation; the camera stays in the web page.

## Closing Chrome tabs (optional)
1. Run `.\.venv\Scripts\python setup_extension.py`.
2. In Chrome, open `chrome://extensions`, turn on **Developer mode**, click **Load unpacked** and choose the `extension` folder.

Then say "close YouTube" and approve. The extension can see your tab titles and addresses and talks only to JARVIS on this PC. Never share `extension/config.js`. Incognito tabs are not included.

## Gmail (optional)
1. At https://console.cloud.google.com create a project and turn on the **Gmail API**.
2. Under **Google Auth Platform**, set the audience to **External** and add your address as a test user.
3. Under **Clients**, create a **Desktop app** client, download the JSON and save it as `data/gmail_client.json`.
4. Run `setup_gmail.py` with the project's Python and sign in.

Then say "check my email". Sending and trashing ask first. While the app is in **Testing**, Google ends the sign-in after 7 days; run `setup_gmail.py` again.

## Repeated requests
JARVIS keeps which actions it ran with each reply (name, arguments, success, not the output), so asking twice runs the action twice. The HISTORY button shows what really ran.

## Safety and privacy
- Only this PC can reach the backend, and requests need a secret token.
- File changes, commands and browser clicks need your approval. No answer within 2 minutes means no.
- An approved command has your full Windows permissions. Read it first.
- In cloud mode your messages go to that provider. Free Gemini data is used to improve Google products. File, command, calendar and page contents are sent only after approval.
- Voice: speech becomes text on this PC, but reply text goes to Microsoft to create the sound.
- Web searches go to outside search services.
- Never share or commit `.env`, `data/` or `config/folders.json`.

## Demo script
1. "Open VS Code", then "open YouTube".
2. "What's due this week?"
3. "Create hello.py that prints hello", approve, then "run it".
4. Turn on voice and ask a question.
5. "Use your browser to search Wikipedia for Calgary."

## Model accuracy
Checks that a model picks the right tool for 32 sample requests. No tool is run.

```powershell
.venv\Scripts\python accuracy.py          # local model, with LM Studio running
.venv\Scripts\python accuracy.py all      # local, Groq and Gemini
```

Use `groq` or `gemini` for one cloud model. Cloud runs send the sample requests and JARVIS's standard prompt, and use your free allowance. Each run is saved in `data/accuracy/` and compared with the last run of the same model.

## Tests

    .\.venv\Scripts\python -m pytest
