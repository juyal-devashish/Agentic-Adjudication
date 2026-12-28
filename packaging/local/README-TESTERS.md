# Adjudication tool: test build for your laptop

This folder runs the adjudication tool on your own computer, in your web browser, at
`http://localhost:8000`. Nobody else can reach it. You need no admin rights and nothing
installed beforehand.

**Synthetic data only.** Use only the sample documents in this folder and the made-up
people and cases already loaded. Never upload real patient or study documents.

## What you need

- **Windows:** Windows 10 or 11 on a standard PC.
- **Mac:** a Mac with Apple Silicon (M1 or later). Intel Macs are not supported.
- About 1.5 GB of free disk space.
- Internet access the first time you run setup (it downloads about 700 MB).
- The Claude API key from the person who shared this folder with you.

## Windows

1. **Extract the zip.** Right-click the zip → *Extract All…* → extract it to a short folder
   such as `C:\Users\<you>\adjudication-test`. Avoid OneDrive folders (Desktop or Documents
   are often synced).
2. **Add the key.** In the extracted folder, open `config`. Copy `api_key.template.txt`,
   rename the copy `api_key.txt`, open it in Notepad, replace the last line with the key,
   and save.
3. **Run setup once.** Double-click `setup.cmd`. If Windows shows "Windows protected your
   PC", click *More info* → *Run anyway*. Setup takes a few minutes. It ends with
   "Setup finished". Press a key to close the window.
4. **Start the app.** Double-click `start.cmd`. Your browser opens the app after a minute.
   **Keep the black window open** while you test. Close it to stop the app.

## Mac

1. **Extract the zip.** Double-click it in Downloads. Move the extracted folder to your
   home folder (not iCloud Drive).
2. **Add the key.** In the folder, open `config`. Duplicate `api_key.template.txt`, rename
   the copy `api_key.txt`, open it in TextEdit, replace the last line with the key, and
   save. (If TextEdit asks, keep it as plain text.)
3. **Run setup once.** Open the *Terminal* app. Type `bash ` (with a space), drag
   `setup.sh` from the folder into the Terminal window, and press Return. Setup takes a few
   minutes and ends with "Setup finished".
4. **Start the app.** Double-click `start.command`. Your browser opens the app after a
   minute. **Keep the Terminal window open** while you test. Close it to stop the app.

## Signing in

Pick a person from the list; the password for everyone is `demo`. Each person has one role
in the pilot study (*Demo Study*):

| Role | Person |
|---|---|
| Study Administrator | Study Administrator |
| Database Programmer | Database Programmer |
| Data Manager | Data Manager |
| Safety Specialist | Safety Specialist |
| CEC Coordinator | CEC Coordinator |
| Adjudicators | Adjudicator A (chairs the committee), Adjudicator B, Adjudicator C |
| Site | Site user 101, Site user 102, Site user 104 |

Start as the **Data Manager**: an AE file is waiting to be imported. Sites upload documents
from the `sample-documents` folder. Use the folder named after the case's subject and AE,
for example `DEMO01-101-0001_AE-001` for subject 101-0001, AE-001.

Scanned pages and photos may be blocked with "cannot verify" on laptops without the OCR
program (Tesseract). That is expected in this build; text PDFs and spreadsheets work.

Teams notices are off in this build. Every notice is still recorded in the app.

## If something goes wrong

The scripts stop with a line starting **PROBLEM:** that says what to do. If that doesn't
help, send a short note of what you did and what you saw, with the files from the `logs`
folder, to Devashish (the developer) by Teams or e-mail. The logs never contain the key.

To start again with fresh test data, ask Devashish for the reset step.
