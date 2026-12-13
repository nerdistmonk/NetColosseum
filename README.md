Run via python, some basic checks and work was done to ensure some level of security, but your mileage may vary.

There is no user registration, it's a simple flat file forum, so you simply make a username and post freely, technically
nothing stops someone from masquerading as another user, a simple forum for a more simple time period I suppose.

## forum68k.py (MacPython 1.5.2)

A backport of `forum-linux.py` for MacPython 1.5.2 on 68k Macs, tested on System 7 under Basilisk68k.

- MacPython only accepts CR line endings, so `forum68k.py` is stored with CR endings and is ready to copy to the Mac as is. GitHub and most Linux editors show it as one long line; to edit it, convert to LF first (`tr '\r' '\n' < forum68k.py > edit.py`) and convert back afterwards (`tr '\n' '\r' < edit.py > forum68k.py`).
- It listens on `localhost:8080`. Set `HOST = ''` in the script to reach it from other machines.
- Data is kept next to the script. Folder names are shortened to fit HFS's 31 character limit.
- Images: PNG, JPEG and GIF only, up to 1MB. They are checked by extension and header and saved unchanged (no PIL, no WebP).
- Press Cmd-. to stop the server.
- The pages use plain HTML 3.2-style markup (tables, `<font>`, no CSS, emoji, `<details>` or placeholders) so they work in Netscape Communicator 4.08, which was also tested. The admin forms are always visible, and locked threads show `[locked]`.
- Forms post to `/post` and redirect with a 302 that has a body, because Netscape 4 won't follow a redirect back to the URL it just posted to.

## pyserv68k.py (static web server for MacPython 1.5.2)

A small read-only web server for 68k Macs, in the spirit of `python3 -m http.server`. If a folder has an `index.html` (or `index.htm`) it is served, otherwise the folder's contents are listed. It is a single file with CR line endings, like `forum68k.py`, and was tested on System 7 under Basilisk68k.

- **Choosing the folder to serve:** set `ROOT` near the top of the script, e.g. `ROOT = "Macintosh HD:Websites"` (Mac paths use `:`). If `ROOT` is empty, a "Choose the folder to serve" dialog appears when the server starts. Cancel it and the server won't start.
- It listens on `localhost:8000`. Set `HOST = ''` to reach it from other machines (see the LAN notes in the setup guide) and change `PORT` if you like.
- Only `GET` and `HEAD` are supported. There are no uploads, no CGI and no logins.
- Requests that try to leave the served folder are refused (`..`, and `:` or `/` inside a name, which could otherwise reach other Mac folders and disks) and get a 404.
- Files are sent in chunks, with a content type chosen from a small built-in table by extension (anything else is `application/octet-stream`).
- Press Cmd-. to stop the server.
- The same security cautions as the forum apply: plain HTTP and no access control, so only serve folders you are happy for everyone on the network to read.

## Setup guide

Both versions are a single script that serves the forum on port 8080 and keeps its data in a `forum_data` folder next to it.

### Common first steps

1. Start the forum (see below for your version).
2. Open it in a browser on the same machine: `http://localhost:8080/`.
3. **Change the admin PIN straight away.** It is `0000` until you do. Use the "Change Admin PIN" form on the forum home page.

### forum-linux.py (modern Linux, Python 3)

```
python3 forum-linux.py
```

Stop it with Ctrl-C. It only listens on `localhost` by default. It is written for current Linux systems and is not meant for classic Mac OS; use `forum68k.py` there.

### forum68k.py (MacPython 1.5.2, 68k Macs)

1. Copy `forum68k.py` to the Mac. It already has CR line endings, which MacPython requires. If a transfer tool changes the line endings and the script won't run, convert it again as described above.
2. In MacPython, open `forum68k.py` in PythonInterpreter, or run `execfile("Volume:Folder:forum68k.py")` from the interpreter window.
3. The server prints `NetColosseum running at http://localhost:8080`. The `forum_data` folder is created next to the script.
4. Stop it with Cmd-. (Command and period).

The server handles one request at a time, which is fine for a small forum.

### LAN setup (trusted home or office network)

1. Make the server listen on all interfaces.
   - `forum68k.py`: change `HOST = 'localhost'` to `HOST = ''` near the top.
   - `forum-linux.py`: change `'localhost'` to `''` in the `HTTPServer((...))` line at the bottom.
2. Find the machine's IP address (on a classic Mac, the TCP/IP or MacTCP control panel; on Linux, `ip addr`).
3. On the other machines, open `http://<that-ip>:8080/`.
4. Allow port 8080 through any firewall on the host if it blocks it (on Linux, for example `sudo ufw allow from 192.168.0.0/24 to any port 8080`, adjusting the subnet to yours).

Notes for old browsers such as Netscape Communicator 4.08:

- If pages won't load, check the browser's proxy settings. A preset proxy (for example a "wayback" proxy) must be switched to a direct connection for LAN addresses.
- Netscape 4 shows an "insecure form submission" warning on every POST over plain HTTP. You can tell it not to show the warning again.
- Placeholders are not supported, so use the field labels.

### Public / internet setup: read this first

**This forum is not built for the open internet. Its security is weak.** If you expose it publicly you accept these risks:

- **Plain HTTP only.** Everything, including the admin PIN and private thread pincodes, travels unencrypted and can be read by anyone on the path. Old browsers like Netscape 4 cannot do modern TLS.
- **The admin PIN is guessable.** It is a short PIN stored in plain text in `admin_pin.txt`, with no rate limiting or lockout, so it can be brute-forced. Admin rights allow deleting posts and threads, renaming the forum and changing the PIN.
- **No real identities.** Anyone can post under any name. There is no registration, sessions or CSRF protection.
- **Easy to flood or stall.** `forum68k.py` serves one connection at a time, so a single slow client can block everyone, and nothing limits spam apart from the 1MB upload cap.
- **No isolation on classic Mac OS.** It has no user accounts or sandboxing, so any bug in the forum code could expose the whole machine. The Python 1.5.2 libraries are very old and unpatched.
- The code validates file names, escapes output and checks uploads, but it has not had a professional security review.

If you still want to expose it, reduce the risk:

1. Do not expose the Mac or the forum directly. Put a modern reverse proxy (nginx, Caddy or similar) on a separate machine in front of it, and have the proxy terminate HTTPS.
2. Have the proxy rate-limit requests, especially `POST /post`, to slow PIN guessing and flooding. Block or restrict `POST /post` from untrusted addresses if you can.
3. Restrict access with a firewall or VPN to people you trust where possible.
4. Choose a long, unusual admin PIN (digits only are fine, but longer is better).
5. Keep backups of `forum_data`. Back up the PIN file separately and do not reuse the PIN anywhere else.
6. Run it on a machine that holds nothing else of value.
