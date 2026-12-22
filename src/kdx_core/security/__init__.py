"""Security level, keys and sealed secrets: what the core protects on its own.

One setting, ``core.security.level`` (``basic`` | ``standard`` | ``strict``), decides what is
encrypted where and how long sign-ins and idle tokens live; nobody has to choose a cipher or
a key file. See ``docs/SECURITY.md``.
"""
