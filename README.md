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
- The pages use plain HTML 3.2-style markup (tables, `<font>`, no CSS, emoji, `<details>` or placeholders) so they work in Netscape Communicator 4.08, which was also tested. The admin forms are always visible, and locked threads show `[locked]`.
- Forms post to `/post` and redirect with a 302 that has a body, because Netscape 4 won't follow a redirect back to the URL it just posted to.
