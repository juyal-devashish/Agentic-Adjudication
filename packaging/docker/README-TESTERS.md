# Clinical event adjudication: test app

This folder runs the adjudication app on your own laptop, in Docker, for testing. It holds
**synthetic data only**: no real patients. Please never upload real documents.

## What you need

- A Windows 10 or 11 laptop, or a Mac.
- Docker Desktop. Installing it may need administrator rights: if your laptop asks for an
  administrator password you don't have, ask IT to install Docker Desktop for you.
- About 10 GB of free disk space, and internet access the first time you start the app.
- The Claude API key, which Devashish sends you. Keep it to yourself.

## 1. Install Docker Desktop (once)

- **Windows:** download and install it from
  <https://docs.docker.com/desktop/setup/install/windows-install/>. If it asks to install or
  update WSL, or to restart, say yes.
- **Mac:** download it from <https://docs.docker.com/desktop/setup/install/mac-install/>,
  choosing **Apple silicon** or **Intel** to match your Mac (Apple menu → About This Mac).

Open Docker Desktop and wait until it says that Docker is running. You can skip signing in
to a Docker account.

## 2. Extract the folder

- **Windows:** right-click the zip and choose **Properties**. At the bottom of the General
  tab, tick **Unblock** and click **OK** (if there is no Unblock box, go on). Then right-click
  the zip again, choose **Extract All…** and pick your **Documents** folder. Unblocking the
  zip first stops Windows from blocking the start file.
- **Mac:** double-click the zip, then move the folder it makes into your **Documents** folder.

## 3. Start the app

Docker Desktop must be running first.

- **Windows:** in the extracted folder, double-click **start.cmd**. If a blue "Windows
  protected your PC" box appears, click **More info**, then **Run anyway**.
- **Mac:** in the extracted folder, right-click **start.command** and choose **Open**, then
  **Open** again. If macOS says it can't check the file, open **System Settings → Privacy &
  Security**, scroll down, click **Open Anyway** for start.command, then try again.

The first time, the window asks for the Claude API key: paste it and press **Enter**. It is
saved in a file named `.env` in the folder, so you're asked only once.

The first start builds the app and can take 5 to 15 minutes. Later starts take seconds.
When it is ready, your browser opens the app at <http://localhost:8000>. If it doesn't, open
that address yourself. You can close the black window; the app keeps running.

## 4. Sign in

Pick a person on the sign-in page. Every password is **demo**.

| Sign in as | Role |
|---|---|
| Data Manager | Imports AE records; looks after cases and assigns adjudicators |
| Site user 101, 102 or 104 | A site: uploads documents and signs them off |
| Safety Specialist | Quality Check and the narrative |
| CEC Coordinator | Runs the adjudication committee |
| Adjudicator A | Adjudicator and committee chair |
| Adjudicator B or C | Adjudicator |
| Study Administrator | Study settings and the AE form |
| Database Programmer | Study settings and the AE form |

Start as the **Data Manager**: an AE file is waiting to be imported. When a site has to
upload documents, use the files in the **sample-documents** folder inside the extracted
folder.

Teams notices are switched off for testing. The app's own task list shows what each person
has to do.

## Stop, start again, start over

To type these commands, open a terminal in the extracted folder:

- **Windows:** in File Explorer, open the folder, click the address bar, type `cmd` and
  press **Enter**.
- **Mac:** open **Terminal**, type `cd ` (with a space), drag the folder into the window and
  press **Enter**.

| To | Do this |
|---|---|
| Stop the app | `docker compose down`, or in Docker Desktop, open **Containers** and stop **adjudication-test**. Your test data is kept. |
| Start it again | Double-click the start file again, or type `docker compose up -d` |
| Start over with fresh test data | `docker compose down -v`, then the start file again. This deletes everything you did in the app. |

If the start file doesn't work, you can start the app by typing
`docker compose up -d --build` in that terminal, then opening <http://localhost:8000>.

## Problems

Send them to **Devashish Juyal**, with:

1. What you did and what you expected.
2. A screenshot of the problem.
3. The app's log: in a terminal in the folder, type `docker compose logs > logs.txt` and
   attach the file **logs.txt**. It holds no API key.

Common fixes:

- **"Docker Desktop is not running":** open Docker Desktop, wait until it says it is
  running, then start the app again.
- **Wrong or expired key:** delete the file `.env` in the folder and start again; you'll be
  asked for the key.
- **Port 8000 already in use:** another program is using it. Open `.env` (Windows: right-click
  it, **Open with → Notepad**; Mac: in a terminal in the folder, type `open -e .env`), add a
  line `WEB_PORT=8100`, save, then start again and open <http://localhost:8100>.
