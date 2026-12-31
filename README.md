# Pipit

A small web browser for Ubuntu that gives memory back. It puts unused tabs to sleep, blocks ads and keeps saved passwords encrypted. Built with Python, GTK 4 and the system's WebKitGTK.

**[Website and screenshots](https://namo1205.github.io/pipit-browser/)**

## Install

For Ubuntu 24.04 or newer:

    cd "$(mktemp -d)" &&
    wget -T 10 -O pipit-browser.deb https://github.com/Namo1205/pipit-browser/releases/latest/download/pipit-browser.deb &&
    sudo apt install ./pipit-browser.deb

Pipit tells you about a new version and installs it when you agree. Running the same commands again also works. To remove it: `sudo apt remove pipit-browser`

To make it the default browser, open Settings and press "Make default".

For more video formats: `sudo apt install gstreamer1.0-plugins-good gstreamer1.0-libav`

## Features

The same list is in the app, with a search: menu, then "What Pipit can do" (F1). The look follows Settings: light, dark or like your system, in six colours.

### Finding things

| Feature | What it does | Keys |
|---|---|---|
| Address bar | Type an address or a search. Known sites are finished for you. F6 changes between the page and the bar. | Ctrl+L |
| Sums | Type 12*7 or =sqrt(2) in the address bar to see the result. | |
| Search words | Type w, yt, map or gh, a space, and what you look for. Add your own in Settings. | |
| Actions | Type what you want to do, such as "screenshot" or "clear". | |
| Other tabs | Start with @tabs, @bookmarks or @history to look only there. | |
| Find in page | Search for a word on this page. | Ctrl+F |
| Search by picture | Right-click a picture to look for others like it. | |
| Selected text | Right-click it to search, translate, read aloud or link to it. | |

### Pages

| Feature | What it does | Keys |
|---|---|---|
| Reading view | Only the article. Change letters, size and ground above it. | Ctrl+Alt+R |
| Read aloud | With the voices of your system, paragraph by paragraph. | Ctrl+Shift+U |
| Page size | Ctrl and the mouse wheel, or the keys. Remembered for each site. | Ctrl++ |
| Screenshot | The whole page as a picture in Downloads. | Ctrl+Shift+S |
| Save as PDF | Straight into Downloads. In the menu. | |
| Print | On paper or into a file. | Ctrl+P |
| Translate | Opens Google's translated copy of a page. A button beside the address offers it when a page is in a language you do not read. | |
| Share | A code for your phone's camera, a link to selected text, or an email. | |
| PDF files | Read, highlight, write, draw and sign in them, then save the result. | |
| Email links | Open in Ubuntu's mail program, or in Gmail, Outlook, Yahoo Mail or a site of yours. In Settings. | |
| Links without tracking | Right-click a link. Parts that only tell who shared it are left out. | |
| Mini player | A video in a small window above all others. In the menu. | |
| Picture from a video | Right-click a video to save the moment you see. | |
| Playing now | A button beside the address while another tab plays sound. | |
| Keep as an app | A page with its own window and its own place in your system's menu. | |
| Text cursor | Select on a page with the arrow keys and Shift. | F7 |
| Full screen | Hides everything but the page. | F11 |
| No connection | Pipit opens the page by itself when you are back. A small game helps you wait. | |

### Tabs

| Feature | What it does | Keys |
|---|---|---|
| New tab | The middle button on + opens the text selected anywhere. | Ctrl+T |
| All tabs | A list with a search, beside the page. | Ctrl+Shift+A |
| Groups | Right-click a tab. Click a group's name to hide its tabs, or put it away for later. | |
| Split view | Two pages side by side. Or drop a tab at the side of a page. | Ctrl+Alt+S |
| Tabs at the side | Easier to read with many tabs. In Settings. | |
| A look at a tab | Hold the mouse over it for a small picture and its memory. | |
| Files and links | Drop them on the tabs to open them. | |
| Reopen | The tab or window closed last. Right-click + to choose one. | Ctrl+Shift+T |
| Several tabs | Pick them with Ctrl or Shift, then right-click one. They can also move to another window. | |
| In the background | Click a link with Ctrl or the middle button. | |

### Memory

| Feature | What it does | Keys |
|---|---|---|
| Sleeping tabs | Tabs you do not use give their memory back and wake when you return. Right-click a tab to keep it awake. | |
| Memory | What each tab uses, and what was given back. | Shift+Escape |
| How much to save | Three levels and a goal in megabytes, in Settings. | |
| On battery | Tabs sleep sooner without the charger. | |

### Your things

| Feature | What it does | Keys |
|---|---|---|
| Bookmarks | Press the star. Drag them on the bar and into folders. | Ctrl+D |
| All bookmarks | Search, edit, import and export. | Ctrl+Shift+O |
| Read later | Keeps a copy that also opens without a connection. | Ctrl+Shift+Y |
| History | Everything you visited, by day. | Ctrl+H |
| Downloads | Also those from before. Right-click one, for example to open all files of its kind by themselves. | Ctrl+J |
| Profiles | Separate bookmarks, logins and passwords for each person. Press the round button at the top. Right-click a link to open it in another profile. | Ctrl+Shift+M |
| Add-ons | Your own scripts and styles for pages. In Settings. | |
| Backup | Everything in one locked file, for another computer. In Settings. | |
| From another browser | Bookmarks, history and passwords. In the menu. | |

### Privacy and safety

| Feature | What it does | Keys |
|---|---|---|
| Ad blocking | Always on. The shield turns it off for one site. | |
| Safety check | Looks at passwords, permissions, lists and updates. In the menu. | |
| Dangerous sites | Pipit warns you, and compares on your computer only. | |
| Passwords | Encrypted, and filled in only when you press the key. Also finds weak and leaked ones, and reads or writes the files of other browsers. | Ctrl+Shift+L |
| Addresses and cards | For long forms. Never the three digits on the back. | |
| What a site may do | Camera, place, sound and more, behind the shield. What no site may ask for is in Settings. | |
| Stay signed in | As in other browsers. Or turn it off in Settings: then Pipit asks for each site, and other logins end when it closes. | |
| Private window | Forgets everything when closed. | Ctrl+Shift+N |
| Guest window | For somebody else. Behind the round button at the top. | |
| Clear data | The last hour, the last week or everything. | Ctrl+Shift+Delete |

Also: Ctrl+, opens Settings, Ctrl+W closes a tab, Ctrl+Tab and Ctrl+1 to Ctrl+9 switch tabs, Ctrl+R reloads, Alt+Left and Alt+Right go back and forward, F12 opens developer tools.

## What it cannot do

These need parts that WebKitGTK, the system's web engine, does not have:

- Video calls in the browser, such as Google Meet, Zoom or Teams.
- Paid films and music with copy protection, such as Netflix or Spotify.
- Passkeys. Sites ask for a password or a code instead.
- Extensions from the Chrome Web Store. Many scripts for Tampermonkey work as add-ons.
- Casting to a television, and pausing a download to go on later.

Pipit has no account and does not sync between computers. A backup file moves everything to another one.

## Memory

- A window without a page needs no web engine, so Pipit does not start one.
- Background tabs sleep after a while. They keep their place, their address and how far you had scrolled, and load again when you look at them. Tabs that play sound, download something or hold a form you have started stay awake.
- WebKit starts page processes ahead of time and then forgets some of them. Pipit ends those.
- Panels, settings and tools are built when you open them and dropped when you close them.
- When your computer runs short of memory, or has moved more of it to the disk than is left, tabs sleep sooner: one after the other, the one you have not used for longest first.
- The page in front sleeps too once nobody could see its window for half an hour, because it is minimised or behind others. It wakes as soon as you see it again.
- The graphics chip draws pages, which keeps videos and scrolling smooth but takes 100 to 200 MB for every page that is awake. "Least memory" under Settings, Memory, Graphics saves that.
- "Memory" in the side rail shows what each tab uses, with the memory of the graphics chip, which many system monitors leave out. In Settings you choose how much to save, or a goal in megabytes.

## Your data

| Folder | Contents |
|---|---|
| `~/.config/pipit/` | Settings |
| `~/.local/share/pipit/` | Bookmarks, history, open tabs, pages to read later, add-ons, site icons, cookies, site storage, ad filters, the list of dangerous sites |
| `profiles/` inside each of these folders | The same for every further profile |
| `~/.local/share/keyrings/Pipit_passwords*.keyring` | Saved passwords, addresses and cards, encrypted, one file for each profile |
| `~/.local/share/applications/` | An entry for each page you keep as an app |
| `~/.cache/pipit/` | Files of the pages you opened, compiled ad filters (about 60 MB) |

You stay signed in to websites when Pipit closes, as in other browsers. Logins that a site itself ends with the browser do end, for example if you did not choose "Remember me", unless Pipit also opens your last tabs again. The cookies and storage of sites are readable by your computer account only, but they are not encrypted, as in other browsers on Linux.

If you turn off "Stay signed in everywhere" in Settings, logins end when Pipit closes. It then asks when you sign in to a site whether to keep that one, and the shield beside the address changes it later. Everything else that pages stored on the disk is deleted when Pipit closes. This was the usual until version 2.0.0; whoever used Pipit then is asked once.

Profiles keep data apart, but they are not a lock: anyone using your computer account can open every profile. Only what is in the keyring is protected, by a main password for each profile.

A backup is one file, encrypted with a password of your choice (AES-256, by GnuPG). It can hold bookmarks, settings, history, add-ons and, if you want, passwords.

## What Pipit contacts

- The sites you open, and the search engine you choose.
- `github.com`, once a day, to look for a new version. Turn it off in Settings, under Updates.
- `raw.githubusercontent.com`, once a day, for the list of dangerous sites. Turn it off in Settings, under Privacy and safety.

Only when you ask for it:

- `easylist.to`, if you turn on weekly ad filter updates or press "Update now".
- The search engine while you type, if you turn on its suggestions. They are off at first. Private windows never ask.
- `translate.google.com`, when you translate a page or a text.
- `lens.google.com`, when you search by picture.
- `api.pwnedpasswords.com`, when you compare your passwords with known leaks. It gets the first five characters of a fingerprint that hundreds of other passwords share, never the password or the site.

There is no Pipit server. The daily check also shows how many people use Pipit: GitHub counts how often a file is downloaded, and Pipit asks for `check-new.json` the first time ever, `check-month.json` the first time in a month and `check-day.json` on other days. All three have the same content, and nothing about you is sent. GitHub sees your network address, as with any visit. The results are [public](https://namo1205.github.io/pipit-browser/numbers.html).

## Ad blocking

EasyList and EasyPrivacy are built in and run inside WebKit. On first start, and after an update, they are compiled for about 10 seconds in a separate process; pages opened before that are not filtered. Lists change only when you press "Update now" in Settings or turn on weekly updates. Turn blocking off for one site with the shield beside the address.

The ads in YouTube's and YouTube Music's videos come from the same place as the videos, so lists cannot stop them. A small script of Pipit's own removes them from what the player is told to play, as uBlock Origin and Brave do; what to remove comes from [uBlock Origin's filters](https://github.com/uBlockOrigin/uAssets) (GPL 3). YouTube changes often. If its ads come back, look for an update of Pipit. Sponsors that a video's makers mention themselves stay.

The lists are by [The EasyList authors](https://easylist.to/), licensed CC BY-SA 3.0.

## Dangerous sites

Pipit warns before it opens a site that is known for stealing passwords, fraud or harmful programs. The list has about 130,000 sites and comes from [HaGeZi's DNS blocklists](https://github.com/hagezi/dns-blocklists) (GPL 3). It is kept on your computer as short fingerprints, so nobody learns which sites you visit. No list is complete: look at the address before you type a password.

## Move from another browser

Open the menu and choose "Import". Bookmarks, with their folders, and history are read directly from Chrome, Chromium, Brave, Edge, Vivaldi, Opera, Firefox and LibreWolf. For passwords, export a file from the other browser first; the window shows the steps. Pipit then offers to delete that file, because anyone who opens it can read it. Signed-in sessions, extensions and payment cards are not copied.

The way back is open too: bookmarks and passwords can be exported for any other browser.

## Saved passwords, addresses and cards

- They are kept by Ubuntu's keyring service in a keyring of their own, encrypted with a main password. Ubuntu asks for that password, so Pipit never sees it. It cannot be recovered. Do not leave it empty: the keyring would then not be encrypted.
- They lock after 10 minutes without use, when Pipit closes, and with "Lock now".
- Pipit never fills in anything by itself. You press the key and choose. The site's address is checked again at that moment, and frames inside a page are never filled.
- Passwords are only saved for and filled in on encrypted (https) pages.
- The three digits on the back of a card are never saved.
- A copied password leaves the clipboard after 30 seconds.
- While they are unlocked, other programs running under your user account could ask the keyring for them. This is how Linux keyrings work.

To back them up, use "Save everything" in Settings, or copy the keyring file listed above. Ubuntu's "Passwords and Keys" application can also open it.

## Password safety

- You stay signed in to websites when Pipit closes. Turn off "Stay signed in everywhere" in Settings to end logins with Pipit, except on sites you choose.
- Unencrypted sites open over HTTPS, or show a warning first. Forms that would send data without encryption are stopped. Devices on your home network are exempt.
- The first time you select a password field on a site, Pipit asks you to check the address. The site's real domain is in bold.
- "Check them" in the passwords window finds weak and repeated passwords on your computer, and leaked ones if you ask for it.
- Crash dumps are off, because they could contain typed text.

Add-ons can read the pages they run on. Their list shows on which sites each one works. Use only those you trust.

Pipit cannot protect you from malware already running on your computer.

## Development

    sudo apt install python3-gi gir1.2-gtk-4.0 gir1.2-webkit-6.0 gir1.2-secret-1
    aa-exec -p pipit-browser -- ./run.py [address or search ...]

Ubuntu 24.04 only lets named applications use the sandbox that isolates web pages. The package sets that up, so install it once before running from source.

    tests/run.sh                 All tests, with a private profile
    tests/run.sh -k suspend      Browser tests matching a name
    tools/measure_ram.py         Memory used by the running browser
    tools/make_icons.py          Draws the icons again

With `xvfb` and `xdotool` installed, tests run on a hidden display and include real key presses and clicks. Without them a window opens and those tests are skipped.

`pipit/core/` must not import GTK. Web views are created only in `pipit/web/view_factory.py`.

    packaging/build_deb.sh       Build the package, and the files of a release, in dist/

To publish a version: change it in `pipit/__init__.py`, build, then create the release `vVERSION` with every file in `dist/release-VERSION`. Pipit finds updates through those files, so none may be missing. `.github/workflows/count.yml` notes the download counts every night on the branch `numbers`.
