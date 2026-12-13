# NetColosseum for MacPython 1.5.2 (68k Mac OS).
#
# A backport of forum.py to Python 1.5.2: no string methods, f-strings, "with",
# list comprehensions, "+=", http.server, email or PIL. Uploaded images are
# checked by their header bytes and stored as they were sent.

import os
import sys
import string
import time
import random
import urllib
import urlparse
import cgi
import shutil
import BaseHTTPServer
import SocketServer

HOST = 'localhost'
PORT = 8080

# MacPython's default memory partition is small, so keep uploads modest.
MAX_FILE_SIZE = 1024 * 1024
MAX_FILE_LABEL = "1MB"
MAX_FORM_OVERHEAD = 64 * 1024

ALLOWED_EXTENSIONS = ['.png', '.jpg', '.jpeg', '.gif']

# Thread folders are "<slug>-<10 digit time>", which must fit HFS's 31 characters.
MAX_SLUG_LENGTH = 20

LOWER = "abcdefghijklmnopqrstuvwxyz"
DIGITS = "0123456789"
SLUG_CHARS = LOWER + DIGITS + "-_"
ID_CHARS = DIGITS + "abcdef_"

if sys.argv and sys.argv[0]:
    BASE_DIR = os.path.dirname(sys.argv[0])
else:
    BASE_DIR = ""
if not BASE_DIR:
    BASE_DIR = os.getcwd()
DATA_DIR = os.path.join(BASE_DIR, "forum_data")
BACK_FILE = os.path.join(BASE_DIR, "back.jpg")
CONFIG_FILE = os.path.join(DATA_DIR, "forum_title.txt")
PIN_FILE = os.path.join(DATA_DIR, "admin_pin.txt")

if not os.path.exists(DATA_DIR):
    os.makedirs(DATA_DIR)


def read_file(path, mode):
    f = open(path, mode)
    try:
        return f.read()
    finally:
        f.close()


def write_file(path, mode, data):
    f = open(path, mode)
    try:
        f.write(data)
    finally:
        f.close()


def get_forum_title():
    if os.path.exists(CONFIG_FILE):
        return string.strip(read_file(CONFIG_FILE, "r"))
    return "NetColosseum"


def set_forum_title(title):
    write_file(CONFIG_FILE, "w", title)


def get_admin_pin():
    if os.path.exists(PIN_FILE):
        return string.strip(read_file(PIN_FILE, "r"))
    return "0000"  # Default initial PIN


def set_admin_pin(pin):
    write_file(PIN_FILE, "w", pin)


def timestamp():
    # 1.5.2 ints are 32 bit, which time.time() has outgrown. "%d" overflows on
    # a long that big, and str() of a long ends in "L".
    return string.replace(str(long(time.time())), "L", "")


# Posts sort by file name, so ids made in the same second must keep their order.
id_counter = [random.randint(0, 0x7FFFFF)]


def new_file_id():
    id_counter[0] = id_counter[0] + 1
    return "%s_%06x" % (timestamp(), id_counter[0])


def clean_line(text):
    text = string.replace(text, "\r", " ")
    return string.strip(string.replace(text, "\n", " "))


def clean_text(text):
    text = string.replace(text, "\r\n", "\n")
    return string.strip(string.replace(text, "\r", "\n"))


def strip_chars(text, chars):
    start = 0
    end = len(text)
    while start < end and string.find(chars, text[start]) >= 0:
        start = start + 1
    while end > start and string.find(chars, text[end - 1]) >= 0:
        end = end - 1
    return text[start:end]


def only_chars(text, allowed):
    for c in text:
        if string.find(allowed, c) < 0:
            return 0
    return 1


def slugify(text):
    out = []
    pending = 0
    for c in string.lower(text):
        if string.find(LOWER + DIGITS + "_", c) >= 0:
            if pending and out:
                out.append("-")
            pending = 0
            out.append(c)
        elif c == "-" or string.find(string.whitespace, c) >= 0:
            pending = 1
    slug = string.join(out, "")[:MAX_SLUG_LENGTH]
    return strip_chars(slug, "-") or "thread"


# Names that reach the file system come from URLs and forms, so they are only
# accepted if they are made of safe characters (no ":" or "/" path separators).
def valid_slug(slug):
    return 0 < len(slug) <= 31 and only_chars(slug, SLUG_CHARS)


def valid_file_id(file_id):
    return 0 < len(file_id) <= 26 and only_chars(file_id, ID_CHARS)


def valid_media_name(name):
    base, ext = os.path.splitext(name)
    return ext in ALLOWED_EXTENSIONS and valid_file_id(base) and len(name) <= 31


def escape(text):
    text = string.replace(text, "&", "&amp;")
    text = string.replace(text, "<", "&lt;")
    text = string.replace(text, ">", "&gt;")
    text = string.replace(text, '"', "&quot;")
    return string.replace(text, "'", "&#x27;")


def linkify(text):
    text = escape(text)
    out = []
    pos = 0
    while 1:
        found = -1
        plen = 0
        for scheme in ("https://", "http://"):
            i = string.find(text, scheme, pos)
            if i >= 0 and (found < 0 or i < found):
                found = i
                plen = len(scheme)
        if found < 0:
            break
        end = found + plen
        while end < len(text) and string.find(string.whitespace, text[end]) < 0:
            end = end + 1
        if end == found + plen:
            out.append(text[pos:end])
            pos = end
            continue
        url = text[found:end]
        out.append(text[pos:found])
        out.append('<a href="%s" target="_blank" rel="noopener">%s</a>' % (url, url))
        pos = end
    out.append(text[pos:])
    return string.join(out, "")


def fill(template, values):
    # One pass, so text inserted for one name is never treated as another.
    out = []
    pos = 0
    while 1:
        start = string.find(template, "{", pos)
        if start < 0:
            break
        end = string.find(template, "}", start)
        if end < 0:
            break
        name = template[start + 1:end]
        if values.has_key(name):
            out.append(template[pos:start])
            out.append(values[name])
            pos = end + 1
        else:
            out.append(template[pos:start + 1])
            pos = start + 1
    out.append(template[pos:])
    return string.join(out, "")


def parse_post(content):
    # Header lines come first; everything after the "BODY:" line start is the message.
    post = {'title': None, 'author': None, 'pin': None, 'body': ""}
    lines = string.split(content, "\n")
    for i in range(len(lines)):
        line = lines[i]
        if line[:5] == "BODY:":
            rest = [line[5:]] + lines[i + 1:]
            post['body'] = string.strip(string.join(rest, "\n"))
            break
        elif line[:6] == "TITLE:":
            post['title'] = line[6:]
        elif line[:7] == "AUTHOR:":
            post['author'] = line[7:]
        elif line[:4] == "PIN:":
            post['pin'] = string.strip(line[4:])
    return post


def text_files(thread_dir):
    files = []
    for name in os.listdir(thread_dir):
        if name[-4:] == ".txt":
            files.append(name)
    files.sort()
    return files


def image_kind(data):
    if data[:8] == "\211PNG\r\n\032\n":
        return "png"
    if data[:3] == "\377\330\377":
        return "jpeg"
    if data[:6] == "GIF87a" or data[:6] == "GIF89a":
        return "gif"
    return None


def ext_kind(ext):
    if ext == ".png":
        return "png"
    if ext == ".gif":
        return "gif"
    return "jpeg"


def quote_pin(pin):
    return urllib.quote(pin)


def header_param(value, key):
    low = string.lower(value)
    start = 0
    while 1:
        i = string.find(low, key + "=", start)
        if i < 0:
            return None
        if i == 0 or string.find(" ;", low[i - 1]) >= 0:
            rest = value[i + len(key) + 1:]
            if rest[:1] == '"':
                j = string.find(rest, '"', 1)
                if j < 0:
                    return None
                return rest[1:j]
            j = string.find(rest, ";")
            if j < 0:
                j = len(rest)
            return string.strip(rest[:j])
        start = i + 1


def parse_multipart(body, content_type):
    # Returns (fields, filename, file data) for a multipart/form-data body.
    fields = {}
    filename = ""
    filedata = None

    boundary = header_param(content_type, "boundary")
    if not boundary:
        return fields, filename, filedata
    delim = "--" + boundary

    pos = string.find(body, delim)
    while pos >= 0:
        pos = pos + len(delim)
        if body[pos:pos + 2] == "--":
            break
        if body[pos:pos + 2] == "\r\n":
            pos = pos + 2
        head_end = string.find(body, "\r\n\r\n", pos)
        if head_end < 0:
            break
        headers = body[pos:head_end]
        data_start = head_end + 4
        data_end = string.find(body, "\r\n" + delim, data_start)
        if data_end < 0:
            break
        data = body[data_start:data_end]

        disposition = None
        for line in string.split(headers, "\r\n"):
            if string.lower(line)[:20] == "content-disposition:":
                disposition = line[20:]
        if disposition:
            name = header_param(disposition, "name")
            part_file = header_param(disposition, "filename")
            if part_file is not None:
                filename = part_file
                filedata = data
            elif name:
                fields[name] = data
        pos = data_end + 2
    return fields, filename, filedata


class ForumServer(BaseHTTPServer.HTTPServer):

    def server_bind(self):
        # The stock version looks the host name up, which fails without a resolver.
        SocketServer.TCPServer.server_bind(self)
        host, port = self.socket.getsockname()
        self.server_name = host
        self.server_port = port


class FlatFileForumHandler(BaseHTTPServer.BaseHTTPRequestHandler):

    # time.gmtime raises IOError on MacPython 1.5.2, and its epoch is 1904,
    # so the stock Date header cannot be generated.
    def date_time_string(self):
        return "Thu, 01 Jan 1970 00:00:00 GMT"

    def do_GET(self):
        parsed_path = urlparse.urlparse(self.path)
        path = strip_chars(urllib.unquote(parsed_path[2]), "/")

        if not path:
            self.render_home()
        elif path[:7] == "thread/":
            thread_slug = path[7:]
            query_params = cgi.parse_qs(parsed_path[4])
            provided_pin = ""
            if query_params.has_key('pin'):
                provided_pin = query_params['pin'][0]
            self.render_thread(thread_slug, provided_pin)
        elif path == "back.jpg" and os.path.exists(BACK_FILE):
            self.serve_file(BACK_FILE)
        elif path[:6] == "media/":
            parts = string.split(path[6:], "/")
            if len(parts) == 2 and valid_slug(parts[0]) and valid_media_name(parts[1]):
                file_path = os.path.join(os.path.join(DATA_DIR, parts[0]), parts[1])
                if os.path.isfile(file_path):
                    self.serve_file(file_path)
                    return
            self.send_error(404, "File Not Found")
        else:
            self.send_error(404, "Page Not Found")

    def do_POST(self):
        try:
            content_length = int(self.headers.getheader('Content-Length', '0'))
        except ValueError:
            self.send_error(400, "Bad Request")
            return

        if content_length > MAX_FILE_SIZE + MAX_FORM_OVERHEAD:
            self.send_error(413, "Payload Too Large (Max %s)" % MAX_FILE_LABEL)
            return

        content_type = self.headers.getheader('Content-Type', '')
        form_data = {}
        uploaded_file = None
        file_name_original = ""

        if string.find(content_type, 'multipart/form-data') >= 0:
            raw_data = self.rfile.read(content_length)
            form_data, file_name_original, uploaded_file = parse_multipart(raw_data, content_type)
        elif string.find(content_type, 'application/x-www-form-urlencoded') >= 0:
            raw_data = self.rfile.read(content_length)
            parsed = cgi.parse_qs(raw_data)
            for key in parsed.keys():
                form_data[key] = parsed[key][0]
        else:
            self.send_error(400, "Bad Request")
            return

        action = form_data.get('action', '')
        admin_pin = get_admin_pin()

        if action == 'create_thread':
            title = clean_line(form_data.get('title', ''))
            author = clean_line(form_data.get('author', '')) or 'Anonymous'
            message = clean_text(form_data.get('message', ''))
            thread_pin = clean_line(form_data.get('thread_pin', ''))

            if title and message:
                thread_slug = "%s-%s" % (slugify(title), timestamp())
                thread_dir = os.path.join(DATA_DIR, thread_slug)

                if valid_slug(thread_slug):
                    if not os.path.exists(thread_dir):
                        os.makedirs(thread_dir)
                    file_id = new_file_id()

                    file_content = "TITLE:%s\nAUTHOR:%s\n" % (title, author)
                    if thread_pin:
                        file_content = file_content + "PIN:%s\n" % thread_pin
                    file_content = file_content + "BODY:%s\n" % message

                    write_file(os.path.join(thread_dir, file_id + ".txt"), "w", file_content)

                    if uploaded_file:
                        self.save_uploaded_image(thread_dir, file_id, uploaded_file, file_name_original)

                    redirect_url = "/thread/" + thread_slug
                    if thread_pin:
                        redirect_url = redirect_url + "?pin=" + quote_pin(thread_pin)
                    self.redirect(redirect_url)
                    return

        elif action == 'reply':
            thread_slug = form_data.get('thread_slug', '')
            author = clean_line(form_data.get('author', '')) or 'Anonymous'
            message = clean_text(form_data.get('message', ''))
            current_pin = clean_line(form_data.get('current_pin', ''))

            thread_dir = os.path.join(DATA_DIR, thread_slug)
            if message and valid_slug(thread_slug) and os.path.exists(thread_dir):
                file_id = new_file_id()
                write_file(os.path.join(thread_dir, file_id + ".txt"), "w",
                           "AUTHOR:%s\nBODY:%s\n" % (author, message))

                if uploaded_file:
                    self.save_uploaded_image(thread_dir, file_id, uploaded_file, file_name_original)

                redirect_url = "/thread/" + thread_slug
                if current_pin:
                    redirect_url = redirect_url + "?pin=" + quote_pin(current_pin)
                self.redirect(redirect_url)
                return

        elif action == 'edit_forum_title':
            new_title = clean_line(form_data.get('new_forum_title', ''))
            pin = string.strip(form_data.get('pin', ''))

            if pin == admin_pin and new_title:
                set_forum_title(new_title)
            self.redirect("/")
            return

        elif action == 'edit_admin_pin':
            old_pin = string.strip(form_data.get('old_pin', ''))
            new_pin = clean_line(form_data.get('new_pin', ''))

            if old_pin == admin_pin and new_pin:
                set_admin_pin(new_pin)
            self.redirect("/")
            return

        elif action == 'edit_thread_title':
            thread_slug = string.strip(form_data.get('thread_slug', ''))
            new_title = clean_line(form_data.get('new_title', ''))
            username = clean_line(form_data.get('username', ''))
            current_pin = clean_line(form_data.get('current_pin', ''))

            thread_dir = os.path.join(DATA_DIR, thread_slug)
            if valid_slug(thread_slug) and os.path.exists(thread_dir) and new_title and username:
                txt_files = text_files(thread_dir)
                if txt_files:
                    first_file_path = os.path.join(thread_dir, txt_files[0])
                    content = read_file(first_file_path, "r")

                    post = parse_post(content)
                    original_author = string.strip(post['author'] or "")

                    if string.lower(username) == string.lower(original_author):
                        lines = string.split(content, "\n")
                        done = 0
                        for i in range(len(lines)):
                            if lines[i][:5] == "BODY:":
                                break
                            if lines[i][:6] == "TITLE:":
                                lines[i] = "TITLE:" + new_title
                                done = 1
                                break
                        updated_content = string.join(lines, "\n")
                        if not done:
                            updated_content = "TITLE:%s\n%s" % (new_title, content)

                        write_file(first_file_path, "w", updated_content)

            redirect_url = "/thread/" + thread_slug
            if current_pin:
                redirect_url = redirect_url + "?pin=" + quote_pin(current_pin)
            self.redirect(redirect_url)
            return

        elif action == 'delete_thread':
            thread_slug = string.strip(form_data.get('thread_slug', ''))
            pin = string.strip(form_data.get('pin', ''))

            if pin == admin_pin:
                thread_dir = os.path.join(DATA_DIR, thread_slug)
                if valid_slug(thread_slug) and os.path.exists(thread_dir):
                    shutil.rmtree(thread_dir)
            self.redirect("/")
            return

        elif action == 'delete_post':
            thread_slug = string.strip(form_data.get('thread_slug', ''))
            file_id = string.strip(form_data.get('file_id', ''))
            pin = string.strip(form_data.get('pin', ''))
            current_pin = clean_line(form_data.get('current_pin', ''))

            if pin == admin_pin and valid_file_id(file_id):
                thread_dir = os.path.join(DATA_DIR, thread_slug)
                if valid_slug(thread_slug) and os.path.exists(thread_dir):
                    txt_path = os.path.join(thread_dir, file_id + ".txt")
                    if os.path.exists(txt_path):
                        os.remove(txt_path)
                    for ext in ALLOWED_EXTENSIONS:
                        img_path = os.path.join(thread_dir, file_id + ext)
                        if os.path.exists(img_path):
                            os.remove(img_path)

            redirect_url = "/thread/" + thread_slug
            if current_pin:
                redirect_url = redirect_url + "?pin=" + quote_pin(current_pin)
            self.redirect(redirect_url)
            return

        self.redirect("/")

    def save_uploaded_image(self, thread_dir, file_id, file_bytes, original_filename):
        if len(file_bytes) > MAX_FILE_SIZE:
            return

        # Browsers can send a full path; keep only the last piece.
        for sep in ("/", "\\", ":"):
            original_filename = string.split(original_filename, sep)[-1]
        ext = string.lower(os.path.splitext(original_filename)[1])
        if ext not in ALLOWED_EXTENSIONS:
            return

        if image_kind(file_bytes) != ext_kind(ext):
            return

        write_file(os.path.join(thread_dir, file_id + ext), "wb", file_bytes)

    def serve_file(self, file_path):
        ext = string.lower(os.path.splitext(file_path)[1])
        content_types = {
            '.png': 'image/png',
            '.jpg': 'image/jpeg',
            '.jpeg': 'image/jpeg',
            '.gif': 'image/gif'
        }
        ct = content_types.get(ext, 'application/octet-stream')

        data = read_file(file_path, 'rb')

        self.send_response(200)
        self.send_header("Content-Type", ct)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def redirect(self, url):
        self.send_response(303)
        self.send_header('Location', url)
        self.end_headers()

    def render_home(self):
        forum_name = get_forum_title()
        threads_html = []
        for dir_name in os.listdir(DATA_DIR):
            thread_path = os.path.join(DATA_DIR, dir_name)
            if valid_slug(dir_name) and os.path.isdir(thread_path):
                files = text_files(thread_path)
                if files:
                    post = parse_post(read_file(os.path.join(thread_path, files[0]), "r"))
                    title = post['title']
                    if title is None:
                        title = dir_name
                    author = post['author']
                    if author is None:
                        author = 'Anonymous'
                    replies = max(0, len(files) - 1)
                    lock_icon = ""
                    if post['pin'] is not None:
                        lock_icon = " \360\237\224\222"
                    threads_html.append(fill(THREAD_CARD, {
                        'slug': dir_name,
                        'title': escape(title),
                        'author': escape(author),
                        'replies': "%d" % replies,
                        'lock': lock_icon}))

        if threads_html:
            threads_html = string.join(threads_html, "")
        else:
            threads_html = "<p>No threads yet. Be the first to start one below!</p>"

        self.send_html(fill(HOME_PAGE, {
            'forum_name': escape(forum_name),
            'threads': threads_html,
            'max_file': MAX_FILE_LABEL}))

    def render_thread(self, thread_slug, provided_pin):
        thread_dir = os.path.join(DATA_DIR, thread_slug)
        if not valid_slug(thread_slug) or not os.path.exists(thread_dir):
            self.send_error(404, "Thread Not Found")
            return

        txt_files = text_files(thread_dir)
        if not txt_files:
            self.send_error(404, "Thread Empty")
            return

        first_post = parse_post(read_file(os.path.join(thread_dir, txt_files[0]), "r"))

        required_pin = first_post['pin']
        if required_pin is not None and provided_pin != required_pin:
            thread_title = first_post['title']
            if thread_title is None:
                thread_title = thread_slug
            self.send_html(fill(LOCKED_PAGE, {
                'title': escape(thread_title),
                'slug': thread_slug}))
            return

        posts_html = []
        thread_title = "Untitled Thread"

        for idx in range(len(txt_files)):
            filename = txt_files[idx]
            file_id = filename[:-4]
            post = parse_post(read_file(os.path.join(thread_dir, filename), "r"))

            if post['title'] is not None and idx == 0:
                thread_title = post['title']

            author = post['author']
            if author is None:
                author = "Anonymous"

            formatted_body = string.replace(linkify(post['body']), "\n", "<br>")

            image_html = ""
            for ext in ALLOWED_EXTENSIONS:
                img_filename = file_id + ext
                if os.path.exists(os.path.join(thread_dir, img_filename)):
                    image_html = '<div class="post-image"><img src="/media/%s/%s" alt="Attached Image"></div>' % (thread_slug, img_filename)
                    break

            delete_post_html = fill(DELETE_POST, {
                'slug': thread_slug,
                'file_id': file_id,
                'pin': escape(provided_pin)})

            posts_html.append(fill(POST_CARD, {
                'author': escape(author),
                'delete': delete_post_html,
                'body': formatted_body,
                'image': image_html}))

        self.send_html(fill(THREAD_PAGE, {
            'title': escape(thread_title),
            'slug': thread_slug,
            'pin': escape(provided_pin),
            'posts': string.join(posts_html, ""),
            'max_file': MAX_FILE_LABEL}))

    def send_html(self, content):
        html_style = ""
        if os.path.exists(BACK_FILE):
            html_style = "background-image: url('/back.jpg'); background-size: cover; background-attachment: fixed; background-position: center;"

        full_page = fill(PAGE, {
            'title': escape(get_forum_title()),
            'style': html_style,
            'content': content})

        self.send_response(200)
        self.send_header("Content-type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(full_page)))
        self.end_headers()
        self.wfile.write(full_page)


THREAD_CARD = """
            <div class="card">
                <h3><a href="/thread/{slug}">{title}</a>{lock}</h3>
                <p class="meta">Started by <strong>{author}</strong> | Replies: {replies}</p>
            </div>
            """

HOME_PAGE = """
        <div class="header-flex">
            <h1 style="margin: 0;">\360\237\217\233\357\270\217 {forum_name}</h1>
            <div class="header-controls">
                <details class="gear-menu">
                    <summary title="Change Admin Code">#</summary>
                    <div class="gear-dropdown">
                        <form method="POST">
                            <input type="hidden" name="action" value="edit_admin_pin">
                            <p style="margin-top:0;"><input type="password" name="old_pin" placeholder="Current PIN" maxlength="4" required></p>
                            <p><input type="password" name="new_pin" placeholder="New PIN" maxlength="4" required></p>
                            <p style="margin-bottom:0;"><button type="submit" class="secondary-btn" style="width:100%;">Update PIN</button></p>
                        </form>
                    </div>
                </details>
                <details class="gear-menu">
                    <summary title="Settings">\342\232\231\357\270\217</summary>
                    <div class="gear-dropdown">
                        <form method="POST">
                            <input type="hidden" name="action" value="edit_forum_title">
                            <p style="margin-top:0;"><input type="text" name="new_forum_title" placeholder="New Forum Name" required></p>
                            <p><input type="password" name="pin" placeholder="Admin PIN" maxlength="4" required></p>
                            <p style="margin-bottom:0;"><button type="submit" class="secondary-btn" style="width:100%;">Save</button></p>
                        </form>
                    </div>
                </details>
            </div>
        </div>

        <div class="section" style="margin-top: 30px;">
            <h2>Threads</h2>
            {threads}
        </div>
        <div class="section">
            <h2>Start a New Thread</h2>
            <form method="POST" enctype="multipart/form-data">
                <input type="hidden" name="action" value="create_thread">
                <p><input type="text" name="author" placeholder="Your Name" required></p>
                <p><input type="text" name="title" placeholder="Thread Title" required></p>
                <p><textarea name="message" placeholder="What's on your mind? (URLs like https://... become links)" rows="4" required></textarea></p>
                <p><input type="password" name="thread_pin" placeholder="Optional Private Thread Pincode (hides contents)" style="max-width: 300px;"></p>
                <p><label class="file-label">Attach Image (Max {max_file}):<br><input type="file" name="image" accept=".png,.jpg,.jpeg,.gif"></label></p>
                <p><button type="submit">Create Thread</button></p>
            </form>
        </div>
        """

LOCKED_PAGE = """
                <p><a href="/">&larr; Back to Forum Home</a></p>
                <h1>\360\237\224\222 {title} (Protected)</h1>
                <div class="card" style="text-align: center; padding: 30px;">
                    <p>This thread is private and protected with a pincode.</p>
                    <form method="GET" action="/thread/{slug}">
                        <p><input type="password" name="pin" placeholder="Enter Thread Pincode" required style="max-width: 250px; margin: 0 auto; display: block;"></p>
                        <p><button type="submit">Unlock Thread</button></p>
                    </form>
                </div>
                """

DELETE_POST = """
                <details class="delete-post-details">
                    <summary title="Delete Post">\360\237\227\221\357\270\217</summary>
                    <form method="POST" style="margin-top: 5px;">
                        <input type="hidden" name="action" value="delete_post">
                        <input type="hidden" name="thread_slug" value="{slug}">
                        <input type="hidden" name="file_id" value="{file_id}">
                        <input type="hidden" name="current_pin" value="{pin}">
                        <input type="password" name="pin" placeholder="Admin PIN" maxlength="4" required style="width: 120px; padding: 4px; display: inline-block;">
                        <button type="submit" class="danger-btn" style="padding: 4px 10px; font-size: 0.85em;">Delete</button>
                    </form>
                </details>
                """

POST_CARD = """
                <div class="card post" style="position: relative;">
                    <div style="display: flex; justify-content: space-between; align-items: flex-start;">
                        <p class="meta" style="margin-top: 0;"><strong>{author}</strong> posted:</p>
                        {delete}
                    </div>
                    <div class="post-body">{body}</div>
                    {image}
                </div>
                """

THREAD_PAGE = """
        <p><a href="/">&larr; Back to Forum Home</a></p>
        <h1>\360\237\224\222 {title}</h1>

        <div class="edit-box-container">
            <div class="edit-box">
                <details>
                    <summary>\342\234\217\357\270\217 Edit Thread Title (Original Creator Only)</summary>
                    <form method="POST" style="margin-top: 10px;">
                        <input type="hidden" name="action" value="edit_thread_title">
                        <input type="hidden" name="thread_slug" value="{slug}">
                        <input type="hidden" name="current_pin" value="{pin}">
                        <p><input type="text" name="new_title" placeholder="New Thread Title" required></p>
                        <p><input type="text" name="username" placeholder="Confirm Your Exact Creator Username" required></p>
                        <p><button type="submit" class="secondary-btn">Save Thread Title</button></p>
                    </form>
                </details>
            </div>

            <div class="edit-box" style="margin-top: 10px;">
                <details>
                    <summary style="color: #cc0000;">\360\237\227\221\357\270\217 Delete Entire Thread (Admin PIN Required)</summary>
                    <form method="POST" style="margin-top: 10px;">
                        <input type="hidden" name="action" value="delete_thread">
                        <input type="hidden" name="thread_slug" value="{slug}">
                        <p><input type="password" name="pin" placeholder="Admin PIN" maxlength="4" required style="max-width: 200px;"></p>
                        <p><button type="submit" class="danger-btn">Permanently Delete Thread</button></p>
                    </form>
                </details>
            </div>
        </div>

        <div class="section" style="margin-top: 20px;">
            {posts}
        </div>
        <div class="section">
            <h3>Post a Reply</h3>
            <form method="POST" enctype="multipart/form-data">
                <input type="hidden" name="action" value="reply">
                <input type="hidden" name="thread_slug" value="{slug}">
                <input type="hidden" name="current_pin" value="{pin}">
                <p><input type="text" name="author" placeholder="Your Name" required></p>
                <p><textarea name="message" placeholder="Write your reply... (URLs become links)" rows="4" required></textarea></p>
                <p><label class="file-label">Attach Image (Max {max_file}):<br><input type="file" name="image" accept=".png,.jpg,.jpeg,.gif"></label></p>
                <p><button type="submit">Post Reply</button></p>
            </form>
        </div>
        """

PAGE = """<!DOCTYPE html>
        <html>
        <head>
            <meta charset="utf-8">
            <title>{title}</title>
            <style>
                html { min-height: 100%; {style} }
                body { font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; max-width: 700px; margin: 40px auto; padding: 20px; line-height: 1.6; background: #fff; color: #333; border-radius: 8px; box-shadow: 0 4px 20px rgba(0,0,0,0.15); }
                h1, h2, h3 { color: #111; }
                a { color: #0066cc; text-decoration: none; }
                a:hover { text-decoration: underline; }
                .card { background: #fff; padding: 15px 20px; border-radius: 6px; border: 1px solid #ddd; margin-bottom: 15px; }
                .meta { font-size: 0.85em; color: #666; margin-top: 5px; }
                .section { margin-bottom: 40px; }
                input[type="text"], input[type="password"], textarea { width: 100%; padding: 10px; border: 1px solid #ccc; border-radius: 4px; box-sizing: border-box; margin-top: 5px; font-family: inherit; }
                .file-label { font-size: 0.9em; color: #555; display: block; margin-top: 10px; }
                input[type="file"] { margin-top: 5px; }
                button { background: #0066cc; color: white; border: none; padding: 10px 18px; border-radius: 4px; cursor: pointer; font-size: 1em; }
                button:hover { background: #0052a3; }
                .secondary-btn { background: #555; }
                .secondary-btn:hover { background: #333; }
                .danger-btn { background: #cc0000; color: white; border: none; padding: 10px 18px; border-radius: 4px; cursor: pointer; font-size: 1em; }
                .danger-btn:hover { background: #990000; }
                .post-image img { max-width: 100%; max-height: 400px; border-radius: 4px; margin-top: 12px; border: 1px solid #eee; display: block; }
                .edit-box { background: #fff; padding: 10px 15px; border-radius: 6px; border: 1px solid #ddd; }
                .edit-box summary { cursor: pointer; color: #0066cc; font-weight: 500; font-size: 0.9em; }
                .header-flex { display: flex; align-items: center; justify-content: space-between; }
                .header-controls { display: flex; gap: 10px; align-items: center; }
                .gear-menu { position: relative; }
                .gear-menu summary { list-style: none; cursor: pointer; font-size: 1.3em; padding: 5px; user-select: none; }
                .gear-menu summary::-webkit-details-marker { display: none; }
                .gear-dropdown { position: absolute; right: 0; background: #fff; border: 1px solid #ddd; padding: 15px; border-radius: 6px; box-shadow: 0 4px 12px rgba(0,0,0,0.1); z-index: 100; width: 240px; margin-top: 5px; }
                .delete-post-details summary { list-style: none; cursor: pointer; font-size: 1.1em; padding: 2px 6px; user-select: none; }
                .delete-post-details summary::-webkit-details-marker { display: none; }
                .delete-post-details form { position: absolute; right: 0; background: #fff; border: 1px solid #ddd; padding: 10px; border-radius: 6px; box-shadow: 0 4px 12px rgba(0,0,0,0.1); z-index: 50; width: 200px; }
            </style>
        </head>
        <body>
            {content}
        </body>
        </html>"""


def main():
    server = ForumServer((HOST, PORT), FlatFileForumHandler)
    print "NetColosseum running at http://%s:%d" % (HOST, PORT)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print "Stopped."


if __name__ == "__main__":
    main()
