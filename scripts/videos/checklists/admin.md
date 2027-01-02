# Checklist: Admin video

`admin.mp4`, 1:37, 1440x1040, made 02 Jan 2027 08:11 from commit b2c8b5c. Picture and sound in step to within 0.01 s (clock test recorded in the same run).

| Nirav's point | How the video meets it | Check |
|---|---|---|
| Presentation tone, not monotone | Voice *Kokoro af_heart* (a neural voice, run locally), speed 1.0, about 155 words a minute, the script written as spoken language. | needs ear |
| Abbreviations read letter by letter | Spoken as: .xlsx as "dot X L S X", Download .xlsx as "Download, dot X L S X", ID as "I D". No all-capital or letters-and-digits word is left for the voice to guess (0 found). Listen to `pronunciation - Kokoro.aiff` in the output folder to confirm each. | machine-checked, passed; needs ear |
| A clear pause after every sentence | 700 ms of silence after each of the 28 sentences (inside a caption: silence added between sentences). Shortest gap measured between captions: 0.71 s. | machine-checked, passed |
| Nothing cut off | Every scene recorded in a fixed 1440x900 window, 1:1 (5 recordings, all 1440x900). Each of the 21 things pointed at, and any open window, lay wholly inside it when acted on. No page was wider than the window. | machine-checked, passed; needs eye |
| Captions never cover the interface | Captions are in a 140 px band below the app; the app's 1440x900 picture is never drawn over. Video size 1440x1040. | machine-checked, passed |
| No real names, e-mails, keys or patient data | Synthetic demo only, company e-mail domain masked in the demo's own config, recorded AI answers, no API key. 19 addresses read on screen (OCR every 4 s), every one synthetic (.example) unless listed here: none. Domains seen: adjudication.example, brennanvalley-mc.example, klinikum-auenstadt.example, larkfield-general.example, northgate-uh.example, riverside-cardio.example, stavholm-heart.example. | machine-checked, passed |
| Picture and sound in step | A page showing its own clock, recorded in the same run, is read back at known times: the recording is within 0.01 s of the clock the narration is placed by. | machine-checked, passed |
| 1 to 3 minutes | 97 s. | machine-checked, passed |

*needs ear* / *needs eye*: play the video to confirm; a machine cannot judge it.
