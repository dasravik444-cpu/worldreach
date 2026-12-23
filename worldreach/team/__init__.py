"""The agent team (owner's plan 20 Dec 2026; LIVE from 23 Dec 2026 with settings.txt TEAM=yes, off by default).

    researcher  reads a business's own website and notes ONE real, checked fact (with the exact sentence and page)
    qualifier   outreach/qualify.py (QUALIFIER=yes) skips chains, franchises and larger firms before a first e-mail
    writer      ONE opening sentence around that fact (Gemini when its key works, else the laptop's model, qwen3:4b)
    checker     blocks anything made up, spammy, too long or personal; any fail sends the standard first e-mail
    live        team/live.py: runs them on live first e-mails, logs everything (table team_log, Sheet tab Agent Team)
    preview     python -m worldreach.team.preview --robot DIR --data COPY --n 20 --out FILE.html : a report, sends nothing

Only the opening sentence of a FIRST e-mail can change; the rest of the e-mail, the follow-ups and every daily limit
stay as they are. The scout and the coach are built elsewhere.
"""
