# Checklist: Admin video

`admin.mp4`, 1:42, 1440x1040, made 01 Jan 2027 13:48 from commit 4acea62. Picture and sound in step to within 0.01 s (clock test recorded in the same run).

| Nirav's point | How the video meets it | Check |
|---|---|---|
| Presentation tone, not monotone | Voice *Samantha (English (US))* (the most natural one installed; a Premium or Enhanced voice is picked up automatically once downloaded), 160 words a minute (slower than the default of about 180), the script written as spoken language. | needs ear |
| Abbreviations read letter by letter | Spoken as: .xlsx as "dot X L S X", Download .xlsx as "Download, dot X L S X", ID as "I D". No all-capital or letters-and-digits word is left for the voice to guess (0 found). Listen to `pronunciation.aiff` in the output folder to confirm each. | machine-checked, passed; needs ear |
| A clear pause after every sentence | 700 ms of silence after each of the 28 sentences (inside a caption: `[[slnc 700]]`). Shortest gap measured between captions: 0.70 s. | machine-checked, passed |
| Nothing cut off | Every scene recorded in a fixed 1440x900 window, 1:1 (5 recordings, all 1440x900). Each of the 21 things pointed at, and any open window, lay wholly inside it when acted on. No page was wider than the window. | machine-checked, passed; needs eye |
| Captions never cover the interface | Captions are in a 140 px band below the app; the app's 1440x900 picture is never drawn over. Video size 1440x1040. | machine-checked, passed |
| No real names, e-mails, keys or patient data | Synthetic demo only, company e-mail domain masked in the demo's own config, recorded AI answers, no API key. 23 addresses read on screen (OCR every 4 s), every one synthetic (.example) unless listed here: none. Domains seen: adjudication.example, brennanvallev-mc.example, brennanvalley-mc.example, klinikum-auenstadt.example, larkfield-general.example, northgate-uh.example, riverside-cardio.example, stavholm-heart.example. | machine-checked, passed |
| Picture and sound in step | A page showing its own clock, recorded in the same run, is read back at known times: the recording is within 0.01 s of the clock the narration is placed by. | machine-checked, passed |
| 1 to 3 minutes | 102 s. | machine-checked, passed |

*needs ear* / *needs eye*: play the video to confirm; a machine cannot judge it.
