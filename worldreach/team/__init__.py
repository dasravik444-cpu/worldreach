"""The agent team (owner's plan, 20 Dec 2026) - a SHADOW feature: it drafts and checks, it never sends anything.

    researcher  reads a business's own website and notes ONE real, checked fact (with the exact sentence and page)
    qualifier   keeps small, owner-run businesses, drops chains and franchises
    writer      the first e-mail built around that fact (today's structure, offer and limits)
    checker     blocks anything made up, spammy, too long or personal; a fail means today's normal first e-mail
    preview     python -m worldreach team preview --data DIR --n 20 --out FILE.html : a report for the owner

Nothing here is used by the live e-mail run (engine.py): it is opt-in, off by default, and the preview opens the
robot's memory read-only. The scout and the coach are built elsewhere.
"""
