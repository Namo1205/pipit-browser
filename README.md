# Pipit

A small web browser for Ubuntu that gives memory back. It puts unused tabs to sleep, blocks ads and keeps saved passwords encrypted. Built with Python, GTK 4 and the system's WebKitGTK.

**[Website and screenshots](https://namo1205.github.io/pipit-browser/)**

## Install

For Ubuntu 24.04 or newer:

    cd /tmp
    wget -T 10 -O pipit-browser.deb https://github.com/Namo1205/pipit-browser/releases/latest/download/pipit-browser.deb
    sudo apt install ./pipit-browser.deb

From version 1.6.0 on, Pipit tells you about a new version and installs it when you agree. Running the same commands again also works. To remove it: `sudo apt remove pipit-browser`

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
| Translate | Opens Google's translated copy of a page. In the menu. |  |
| Search for selected text | Select words on a page and right-click them. |  |
| Spelling | Mistakes are underlined. Right-click one for suggestions. |  |
| Full screen | Hides everything but the page. | F11 |

### Tabs

| Feature | What it does | Keys |
|---|---|---|
| New tab | Or press + beside your tabs. | Ctrl+T |
| New window | Shares its logins with your other windows. | Ctrl+N |
| Reopen closed tab | Brings back the last one, with its history. | Ctrl+Shift+T |
| All tabs and memory | Find a tab, see memory used, put tabs to sleep. | Ctrl+Shift+A |
| Tab menu | Right-click a tab to pin, mute, copy or move it to a window. |  |
| Tabs at the side | Easier to read with many tabs. Turn on in Settings. |  |
| Open in the background | Hold Ctrl and click a link, or use the middle button. |  |

### Privacy and safety

| Feature | What it does | Keys |
|---|---|---|
| Ad blocking | Always on. Press the shield to turn it off for one site. |  |
| Private window | Forgets everything when closed. | Ctrl+Shift+N |
| Clear everything | Closes all tabs and deletes history and logins. | Ctrl+Shift+Delete |
| Stay signed in | Pipit asks when you sign in to a site. The shield changes it later. Other logins end when Pipit closes. |  |
| Saved passwords | Encrypted, and filled in only when you press the key. | Ctrl+Shift+L |
| Strong passwords | Press the key in a sign-up form to create one. |  |
| Password check | Asks you to check the address before a first password. |  |
| Secure connections | Warns before opening a page that is not encrypted. |  |

### Your things

| Feature | What it does | Keys |
|---|---|---|
| Profiles | Separate bookmarks, history, logins and passwords, for each person or for work and home. Press the round button at the top. |  |
| Bookmarks | Press the star. They fill the bar under the address, where you can drag, right-click and sort them into folders. | Ctrl+D |
| All bookmarks | Search, edit, import and export them. | Ctrl+Shift+O |
| History | Pages you have visited. | Ctrl+H |
| Downloads | Files saved since Pipit was opened. | Ctrl+J |
| Import from another browser | Bookmarks with their folders, history and passwords. In the menu. |  |
| Updates | Pipit tells you when a new version is ready and installs it when you agree. |  |

Also: Ctrl+, opens Settings, Ctrl+W closes a tab, Ctrl+Tab and Ctrl+1 to Ctrl+9 switch tabs, Ctrl+R reloads, Alt+Left and Alt+Right go back and forward, F12 opens developer tools.

## Your data

| Folder | Contents |
|---|---|
| `~/.config/pipit/` | Settings |
| `~/.local/share/pipit/` | Bookmarks, history, site icons, cookies, site storage, downloaded ad filters |
| `profiles/` inside each of these folders | The same for every further profile |
| `~/.local/share/keyrings/Pipit_passwords*.keyring` | Saved passwords, encrypted, one file for each profile |
| `~/.cache/pipit/` | Files of the pages you opened, compiled ad filters (about 60 MB) |

Logins end when Pipit closes, unless you choose to stay signed in. Pipit asks when you sign in to a site, and the shield beside the address changes it later; Pipit then keeps that site's cookies. While Pipit is open it stores files of the pages you visit on the disk, so that they open faster in another tab. It deletes them when it closes, unless you stay signed in everywhere. "Stay signed in everywhere" in Settings keeps the cookies and storage of all sites. Neither is encrypted, as in other browsers on Linux.

Profiles keep data apart, but they are not a lock: anyone using your computer account can open every profile. Only the saved passwords are protected, by a main password for each profile.

## What Pipit contacts

- The sites you open, and the search engine you choose.
- `github.com`, once a day, to look for a new version. Turn it off in Settings, under Updates.
- `easylist.to`, only if you turn on weekly ad filter updates or press "Update now".
- `translate.google.com`, only when you translate a page.

There is no Pipit server. The daily check also shows how many people use Pipit: GitHub counts how often a file is downloaded, and Pipit asks for `check-new.json` the first time ever, `check-month.json` the first time in a month and `check-day.json` on other days. All three have the same content, and nothing about you is sent. GitHub sees your network address, as with any visit. The results are [public](https://namo1205.github.io/pipit-browser/numbers.html).

## Ad blocking

EasyList and EasyPrivacy are built in and run inside WebKit. On first start, and after an update, they are compiled for about 10 seconds in a separate process; pages opened before that are not filtered. Lists change only when you press "Update now" in Settings or turn on weekly updates. Turn blocking off for one site with the shield beside the address.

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

- Logins are kept in memory and end when Pipit closes, except on sites you choose.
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

    packaging/build_deb.sh       Build the package, and the files of a release, in dist/

To publish a version: change it in `pipit/__init__.py`, build, then create the release `vVERSION` with every file in `dist/release-VERSION`. Pipit finds updates through those files, so none may be missing. `.github/workflows/count.yml` notes the download counts every night on the branch `numbers`.

## Licence

GPL 3 or later, see [LICENSE](LICENSE). The filter lists in `pipit/data/filters/` are by The EasyList authors, CC BY-SA 3.0.
