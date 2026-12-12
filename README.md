# Thumbnail Studio

**[Website](https://trallebarre.github.io/thumbnail-studio/) · [Download for Windows](https://github.com/TralleBarre/thumbnail-studio/releases/latest/download/ThumbnailStudio.exe)**

![Thumbnail Studio editor](docs/img/editor.jpg)

A free desktop app for making YouTube, Shorts/TikTok and stream thumbnails that get clicked.
Same design as ChatLens: frameless window, 12 gradient themes, frosted glass, Google sign-in.

## Run

```
python -m pip install PySide6
python thumbnailstudio.py
```

Build the exe:

```
python make_icon.py
python -m PyInstaller --noconfirm --onefile --windowed --name ThumbnailStudio --icon thumbnailstudio.ico --add-data "thumbnailstudio.ico;." --exclude-module numpy --exclude-module tkinter thumbnailstudio.py
```

then `install.ps1` copies it to the Desktop, adds a Start menu shortcut ("Thumbnail Studio") and starts it.

## Sign in with Google (required)

Works exactly like ChatLens (browser + local 127.0.0.1 loopback + PKCE, only name/email/picture).
The OAuth client is read from `secrets_local.py`, which is **not** in git (Google revokes client secrets
that show up in public repositories). To build it yourself: copy `secrets_local.example.py` to
`secrets_local.py` and fill in a Google "Desktop app" OAuth client (Google Cloud > APIs & Services >
Credentials; consent screen app name Thumbnail Studio, Publish app). Without the file the sign-in page shows a
one-time setup form instead. The release exe has the values built in.

## Features

- **Start page**: 4 canvas sizes (YouTube 1280x720, Shorts/TikTok 1080x1920, Square, Full HD), 7 templates
  rendered live at the chosen size (Blank, Shocked, Versus, Tutorial, Before/After, Top 10, Gaming),
  recent projects with previews, Open project.
- **Editor**: tool rail (Text, Photo, Emoji, Shape, Backdrop, Preview), canvas with move / scale / rotate
  handles, snapping to center lines, thirds and edges (hold Alt to turn off), drag & drop photos onto the
  canvas, paste images with Ctrl+V.
- **Text**: any of the bold thumbnail fonts on the PC (Impact, Arial Black, Segoe UI Black...), size, ALL
  CAPS, gradient fill, thick outline + second outline, letter spacing, line height.
- **Photos**: Remove background (smart flood fill from the edges, tuned by "Cut-out strength"; uses the
  `rembg` AI model automatically if it is installed), white sticker outline, round corners, brightness,
  color, pop, flip, replace, restore original.
- **Emoji stickers** (42) and **shapes**: box, rounded, pill, circle, ring, arrow, comic burst, star.
- **Every layer**: drop shadow (strength, distance, softness), glow (color, size), rotation, opacity.
- **Backgrounds**: gradient, radial, split (Versus / Before-After with divider), solid or photo (blur,
  darken), plus light rays and vignette.
- **Layers list**: show/hide, lock, reorder, duplicate, delete, rename.
- **Undo / redo** (100 steps).
- **Feed preview**: your thumbnail in a home-feed card and an "up next" sidebar row (dark/light), with
  your own title and channel name, plus a readability check that warns when text is under 8 px tall
  at sidebar size.
- **Export**: JPG or PNG, "Keep it under 2 MB" (YouTube's limit, finds the best JPG quality that fits),
  copy to clipboard.
- **Projects**: `.thumb` files (JSON with the images embedded and a preview), saved to
  `Documents\Thumbnail Studio` by default. Unsaved changes are asked about before leaving or closing.

Shortcuts: Ctrl+Z / Ctrl+Y undo/redo, Ctrl+D duplicate, Del delete, arrows nudge (Shift = 10 px),
Ctrl+C / Ctrl+V copy/paste layer, Ctrl+[ / Ctrl+] layer order, Ctrl+S save, Ctrl+Shift+S save as,
Ctrl+E export, Ctrl+O open, Shift while rotating = 15° steps, double-click text to edit, double-click a
photo to replace it.

Settings live in `%USERPROFILE%\.thumbnailstudio\config.json`.

## Files

| File | What it is |
| --- | --- |
| `thumbnailstudio.py` | App window, sign-in page, start page, settings / export / feed preview overlays, `main()` |
| `editor.py` | Editor page: canvas with handles, property panel, layers list, emoji/shape pickers |
| `doc.py` | Document model and renderer: text/shape/image sprites, outline, shadow, glow, backgrounds, background removal, templates, project files |
| `ui.py` | Theme, glass panels, buttons, sliders, color picker row, overlays (shared look with ChatLens) |
| `auth.py` | Sign in with Google |
| `make_icon.py`, `install.ps1` | Icon and installer |
