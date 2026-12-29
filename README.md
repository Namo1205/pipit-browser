# Pipit

A small web browser for Ubuntu that gives memory back. It puts unused tabs to sleep, blocks ads and keeps saved passwords encrypted. Built with Python, GTK 4 and the system's WebKitGTK.

**[Website and screenshots](https://namo1205.github.io/pipit-browser/)**

## Install

For Ubuntu 24.04 or newer:

    cd /tmp
    wget -T 10 -O pipit-browser.deb https://github.com/Namo1205/pipit-browser/releases/latest/download/pipit-browser.deb
    sudo apt install ./pipit-browser.deb

Run the same commands again to update. To remove it: `sudo apt remove pipit-browser`

To make it the default browser, open Settings and press "Make default".

For more video formats: `sudo apt install gstreamer1.0-plugins-good gstreamer1.0-libav`

## Features

The same list is in the app: menu, then "What Pipit can do" (F1). Pipit uses a light theme by default; dark is in Settings.

### Browsing

| Feature | What it does | Keys |
|---|---|---|
| Address bar | Type an address or a search. Sites you know are suggested. | Ctrl+L |
| Find in page | Search for a word on this page. | Ctrl+F |
| Reading view | Shows only the article, without menus or clutter. | Ctrl+Alt+R |
| Zoom | Make a page larger or smaller. Ctrl+0 resets it. | Ctrl++  Ctrl+- |
| Print or save as PDF | Choose "Print to File" for a PDF. | Ctrl+P |
| Screenshot | Saves the whole page as a picture in Downloads. | Ctrl+Shift+S |
| Full screen | Hides everything but the page. | F11 |

### Tabs

| Feature | What it does | Keys |
|---|---|---|
| New tab | Or press + beside your tabs. | Ctrl+T |
| Reopen closed tab | Brings back the last one, with its history. | Ctrl+Shift+T |
| All tabs and memory | Find a tab, see memory used, put tabs to sleep. | Ctrl+Shift+A |
| Tab menu | Right-click a tab to pin, mute, copy or close it. |  |
| Tabs at the side | Easier to read with many tabs. Turn on in Settings. |  |
| Open in the background | Hold Ctrl and click a link, or use the middle button. |  |

### Privacy and safety

| Feature | What it does | Keys |
|---|---|---|
| Ad blocking | Always on. Press the shield to turn it off for one site. |  |
| Private window | Forgets everything when closed. | Ctrl+Shift+N |
| Clear everything | Closes all tabs and deletes history and logins. | Ctrl+Shift+Delete |
| Saved passwords | Encrypted, and filled in only when you press the key. | Ctrl+Shift+L |
| Strong passwords | Press the key in a sign-up form to create one. |  |
| Password check | Asks you to check the address before a first password. |  |
| Secure connections | Warns before opening a page that is not encrypted. |  |

### Your things

| Feature | What it does | Keys |
|---|---|---|
| Bookmarks | Press the star. Folders and bookmarks appear under the address bar. | Ctrl+D |
| History | Pages you have visited. | Ctrl+H |
| Downloads | Files saved since Pipit was opened. | Ctrl+J |
| Import from another browser | Bookmarks with their folders, history and passwords. In the menu. |  |

Also: Ctrl+, opens Settings, Ctrl+W closes a tab, Ctrl+Tab and Ctrl+1 to Ctrl+9 switch tabs, Ctrl+R reloads, Alt+Left and Alt+Right go back and forward, F12 opens developer tools.

## Your data

| Folder | Contents |
|---|---|
| `~/.config/pipit/` | Settings |
| `~/.local/share/pipit/` | Bookmarks, history, cookies, site storage, downloaded ad filters |
| `~/.local/share/keyrings/Pipit_passwords.keyring` | Saved passwords, encrypted |
| `~/.cache/pipit/` | Cache, compiled ad filters (about 60 MB) |

Cookies and site storage are saved only if "Stay signed in after closing" is on. It is off by default.

## Ad blocking

EasyList and EasyPrivacy are built in and run inside WebKit. On first start, and after an update, they are compiled for about 10 seconds in a separate process; pages opened before that are not filtered. Lists change only when you press "Update ad filters now" or turn on weekly updates. Turn blocking off for one site with the shield beside the address.

Ads served by the site itself, such as YouTube's video ads, may still appear. The lists are by [The EasyList authors](https://easylist.to/), licensed CC BY-SA 3.0.

## Move from another browser

Open the menu and choose "Import from another browser". Bookmarks, with their folders, and history are read directly from Chrome, Chromium, Brave, Edge, Vivaldi, Opera, Firefox and LibreWolf. For passwords, export a file from the other browser first; the window shows the steps. Pipit then offers to delete that file, because anyone who opens it can read it. Signed-in sessions, extensions and payment cards are not copied.

## Saved passwords

- They are kept by Ubuntu's keyring service in a keyring of their own, encrypted with a main password. Ubuntu asks for that password, so Pipit never sees it. It cannot be recovered. Do not leave it empty: the keyring would then not be encrypted.
- They lock after 10 minutes without use, when Pipit closes, and with "Clear everything".
- Pipit never fills in anything by itself. You press the key and choose. The site's address is checked again at that moment, and frames inside a page are never filled.
- Passwords are only saved for and filled in on encrypted (https) pages.
- A copied password leaves the clipboard after 30 seconds.
- While they are unlocked, other programs running under your user account could ask the keyring for them. This is how Linux keyrings work.

To back them up, copy the keyring file listed above. Ubuntu's "Passwords and Keys" application can also open it.

## Password safety

- Logins are kept in memory and end when Pipit closes.
- Unencrypted sites open over HTTPS, or show a warning first. Forms that would send data without encryption are stopped. Devices on your home network are exempt.
- The first time you select a password field on a site, Pipit asks you to check the address. The site's real domain is in bold.
- Crash dumps are off, because they could contain typed text.

Pipit has no list of known phishing sites and does not support passkeys. It cannot protect you from malware already running on your computer.

## Development

    sudo apt install python3-gi gir1.2-gtk-4.0 gir1.2-webkit-6.0 gir1.2-secret-1
    aa-exec -p pipit-browser -- ./run.py [address or search ...]

Ubuntu 24.04 only lets named applications use the sandbox that isolates web pages. The package sets that up, so install it once before running from source.

    tests/run.sh                 All tests, with a private profile
    tests/run.sh -k suspend      Browser tests matching a name
    tools/measure_ram.py         Memory used by the running browser

With `xvfb` and `xdotool` installed, tests run on a hidden display and include real key presses and clicks. Without them a window opens and those tests are skipped.

`pipit/core/` must not import GTK. Web views are created only in `pipit/web/view_factory.py`.

    packaging/build_deb.sh       Build the package in dist/

## Licence

GPL 3 or later, see [LICENSE](LICENSE). The filter lists in `pipit/data/filters/` are by The EasyList authors, CC BY-SA 3.0.
