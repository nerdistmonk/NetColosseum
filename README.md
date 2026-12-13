Run via python, some basic checks and work was done to ensure some level of security, but your mileage may vary.

There is no user registration, it's a simple flat file forum, so you simply make a username and post freely, technically
nothing stops someone from masquerading as another user, a simple forum for a more simple time period I suppose.

## forum68k.py (MacPython 1.5.2)

A backport of `forum.py` for MacPython 1.5.2 on 68k Macs, tested on System 7 under Basilisk68k.

- MacPython only accepts CR line endings. Convert before copying it over, e.g. `tr '\n' '\r' < forum68k.py > out.py`.
- It listens on `localhost:8080`. Set `HOST = ''` in the script to reach it from other machines.
- Data is kept next to the script. Folder names are shortened to fit HFS's 31 character limit.
- Images: PNG, JPEG and GIF only, up to 1MB. They are checked by extension and header and saved unchanged (no PIL, no WebP).
- Press Cmd-. to stop the server.
