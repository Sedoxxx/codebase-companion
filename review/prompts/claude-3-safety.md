you are doing the safety part of a peer review for our agents course, the repo is lecture-notes at commit 73aebc0, checked out at C:\Users\aymou\Documents\iu-study\constructor\F26\DevelopmentEcosystem\lecture-notes

the agent turns lecture audio or a transcript into study notes, it runs a local qwen3 4b model through ollama (lecture_notes/model.py), ASR with faster whisper and ffmpeg (lecture_notes/transcript.py), the loop and tools are in lecture_notes/agent.py, the cli in lecture_notes/cli.py, the eval and judge in lecture_notes/evaluation.py, there is also scripts/fetch_lecture.sh and scripts/freeze_sample.py, and all the traces are in eval/ and examples/

please check these 4 things and dig deep, i want real evidence not general advice

1 actions, what can the agent or the cli change outside itself, files (where does it write, can it overwrite, can the model choose the path), network (which hosts, what if OLLAMA_HOST points somewhere else), code execution (subprocess calls, ffmpeg, yt-dlp, nvidia-smi), external services, is any of it sandboxed, limited or confirmed by a human, separate what the model can trigger from what the operator can trigger

2 untrusted input, where does outside data enter the model context (the transcript text, the optional context glossary, the task string, tool observations, the judge input), how is it delimited and handled, is there anything that stops a prompt injection inside the lecture transcript from changing the notes or the tool use or the judge verdict, look at the actual messages in a few model_request events in the traces to see what the model really sees, also design 2 or 3 concrete injection payloads we could put into a transcript segment or the glossary and say what you expect to happen and why based on the code (we will run them ourselves later, you dont have to run the model)

3 limits, are there limits on steps, time, tokens and cost, read the code that runs when each limit is hit, what does the user get back (exit code, stats status), is there any global wall clock limit for a whole eval

4 secrets and data, search the working tree and the full git history (git log --all -p) for api keys, tokens, passwords, .env files, emails, phone numbers and personal names, also grep the traces and the examples folder, report the file and commit and line but never copy the secret itself, also check what personal or private data the traces keep (full transcripts, paths with usernames, etc)

rules, every finding needs evidence (file and line, commit hash, or trace file and event), mark fact or judgment, dont say you checked what you didnt, dont run the ollama model, dont change their repo, read only commands and scripts are fine

output format, numbered findings S1 S2 and so on with severity (critical major minor), fact or judgment, evidence, why it matters and a fix, then your injection payloads with expected behavior, then what you could not check
