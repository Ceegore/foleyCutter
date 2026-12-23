# User guide

A German version of this manual is in `USER_GUIDE.de.md`.

This guide takes you through Foley Sound Studio, from the recording to the finished files. It
describes the current state of development. Nothing is accepted or exported by itself.

The short version:

1. Create a project and import video or audio files.
2. Let the app **Detect sounds**. Every sound it finds becomes a clip.
3. Listen through them on the right and decide with **A**, **D** or **S**.
4. Where needed, adjust the cut in the waveform.
5. Export the accepted clips.

The window has three columns: **Import** and the **Sources** on the left, the editor with the
waveform in the middle, the **Clips** on the right. At the top are **Requests**, **Batch**,
**Loop** and **Close project**, at the bottom the counter bar with **Export**.

## Install and first start

Download `Foley-Sound-Studio-Setup-<version>.exe` from the
[releases page](https://github.com/Ceegore/foleyCutter/releases/latest) and run it. It installs
for your user account only, without administrator rights, by default into
`%LOCALAPPDATA%\Programs\Foley Sound Studio`, and adds **Foley Sound Studio** to the Start menu.
The setup is not code-signed, so Windows may show "Windows protected your PC": click
**More info**, then **Run anyway**.

**FFmpeg.** The app reads video and audio files with FFmpeg, a separate free program that is
not part of the installer. If you do not have it yet, install it, for example in a terminal
with `winget install Gyan.FFmpeg`, or download a Windows build from ffmpeg.org and unpack it.

At the first start the app looks for `ffmpeg.exe` and `ffprobe.exe`: in a folder named `ffmpeg`
next to the app, in the folders on `PATH`, in the winget, Scoop and Chocolatey folders and in
`C:\ffmpeg`. If it finds them it starts without asking. Otherwise it shows **FFmpeg is needed**:

- **Choose folder…**: pick the folder that contains both programs (usually the `bin` folder of
  the FFmpeg you unpacked).
- **Search again**: repeat the search after you have installed FFmpeg.
- **Quit**: close the app.

The app remembers which FFmpeg it uses, because every clip records which FFmpeg read it. If
those files change later, for example after an update, the app says **FFmpeg has changed** and
asks whether to use the files that are there now. To switch to a different FFmpeg yourself,
use **Settings** (see below).

To remove the app, use **Installed apps** in the Windows settings or
`Uninstall Foley Sound Studio.exe` in the install folder. Your settings and projects are kept.

Developers can also run the app from the source code; see `BUILD.md`.

## 1. Prepare a project

Start the app. The start screen gives you these options.

- **Create new project**: the chosen folder must be empty, or a new subfolder.
- **Open existing project**: opens an existing project folder.
- **Recent projects**: one click opens the project again. The cross next to it only removes the
  entry from the list; the project itself is kept.

All data stays in the project folder on your computer.

### Settings

The app starts in English, or in German if Windows is set to German. The gear button on the
start screen and in the project header opens **Settings**, where you choose **English** or
**Deutsch** under **Language**. The change applies at once and is remembered. Messages already
on screen may stay in the previous language until your next action.

If the audio engine is busy at that moment, the app tells you that its messages may stay in
the previous language until you restart the app.

**FFmpeg.** Below the language, Settings shows which FFmpeg the app uses: its version and the
paths of `ffmpeg.exe` and `ffprobe.exe`. In the installed app, **Change…** lets you pick
another folder that contains both programs. The app checks them and then says that the new
FFmpeg is used after a restart; **Restart now** restarts the app at once (an open project is
closed, nothing is lost), or you keep working and the change applies at the next start. If
the folder does not contain both programs, or the files are not FFmpeg, the app says so and
keeps the FFmpeg it had. When the app runs from the source code, the FFmpeg is fixed by the
development setup and is only shown.

## 2. Import sources

The **Import** area on the left gives you three ways.

- **Choose files…** for one or more files.
- **Choose folder…** takes all media files in the folder and its subfolders.
- Drag files or folders from Explorer into the window. This does not work while a dialog is
  open.

These formats are supported.

| Type | Extensions |
|---|---|
| Video | mp4, m4v, mov, mkv, webm, avi, mts, m2ts |
| Audio | wav, flac, mp3, ogg, opus, m4a, aac, aif, aiff |

Two checkboxes control how files are imported.

- **Reference only, do not copy** (normally off): the original stays where it is, and you must
  not move or change it afterwards. Unchecked, the file is copied into the project and
  verified.
- **Show preview before import** (normally on): first shows size, length, audio tracks and
  errors for each file.

In the preview you pick the right audio track for files that have several. If you pick none,
the first one is used. Confirm with **Import** (**Reference** when referencing), or discard the
selection with **Cancel**.

Each source then appears under **Sources** with its channels and length. Click it to select it.
A warning sign on a source points to something unusual; the text appears when you hover over
it.

| Note on import | Meaning |
|---|---|
| Several audio tracks – the first one is used | Check that this is the right track. |
| More than two channels – mixed down to stereo | All cuts are based on this mix. |
| The audio starts later than the picture | Times count from the start of the audio, not the picture. |
| Gaps in the audio track were filled with silence | Times still match the picture. |
| Gaps in the audio track – times may differ from the picture | Check when comparing with the picture. |
| Audio shorter than stated – the file is probably incomplete | Check the original, copy it again if needed. |
| Damaged sections were skipped | Audio may be missing in those places. |
| Incomplete WAV header – the recording was probably interrupted | Check the end of the recording. |
| Source already known – relinked | The file was already in the project. |

## 3. Use automatic detection

After the import, **Next step: find the sounds** appears on the left. Choose a **Profile** and
click **Detect sounds**. The number in the button says how many new sources will be processed.
The clips appear one after another in the list on the right.

### Batch processing

If you want to pick the sources yourself, for example to run detection on them again with
another profile, open **Batch** at the top.

1. Choose the **Profile** under **New batch**.
2. Check the sources, or **Select all**. At most 500 sources per batch.
3. Press **Start batch**.

The batch keeps running in the background, even if you close the dialog. The **Batch** button
shows the progress, and a message appears at the end. Under **Active batch** you see the status
and number of clips for each source.

- **Pause** and **Resume** halt the batch and let it continue.
- **Cancel** ends it for good. Finished clips are kept.
- **Retry** starts failed or interrupted sources again.

A problem with one source does not hold up the others. You find earlier batches under **Batch
history**; a click opens their state.

If you run detection on the same source again, completely identical cuts are not created twice.

### What detection does

Detection looks for where the recording contains sound and where you only hear the room. Each
sound becomes a clip: with about 5 ms of lead-in before the onset, the complete tail back down
to the room level, and short fades (2 ms in, 5 ms out) so the edges do not click. A sound stays
in one piece, however long it is. The clips are WAV, PCM24, 48 kHz with the channels of the
source.

The profile sets what counts as *one* gesture.

| Profile | Joins what is closer together than | Meant for |
|---|---|---|
| **Impulse** | 40 ms | single clicks, keys, fast hits |
| **General** | 150 ms | footsteps (heel and ball stay one step), handling, doors |
| **Event** | 350 ms | longer gestures, phrases, sequences made of several parts |
| **Texture** | – | steady beds (rain, cloth, room tone) as a basis for loops |

If two events ring into each other (a hit falls into the tail of the one before), the cut is
made just before the second attack. Such clips carry the warning
**Fade overlaps the sound – check start and end**; listen closely to these.

Limits you should know.

- An event must be about 10 dB above the room level. Anything quieter is not proposed; cut it
  by hand.
- If nothing stands out from the room, no clip is created. The source then counts as
  **Without separate sounds**. This is not an error. For a recording that is steady and loud
  throughout, **Texture** is the right profile.
- A single clip is at most 5 minutes long, a source at most 60 minutes.
- Detection is a proposal and does not replace listening. It was tested on synthetic recordings
  with known events, not on your material.

## 4. Listen to clips

The clips of all sources are listed under **Clips** on the right. Each row shows the name, a
small waveform, the length and, after **@**, the position in the source. The small waveform is
scaled to its own peak level: it shows the shape, not the loudness.

### Listen through quickly

- **Play automatically** (on): a clip plays as soon as you select it.
- **Advance after decision** (on): after you accept, reject or defer, the next clip is selected
  at once.
- **Down/Up arrow** changes the clip, also across the page boundary.
- **Undo** or **Ctrl+Z** takes back the last decision.

That is usually all you need: listen, press **A**, **D** or **S**, listen on.

When you select a clip, the editor jumps to its source, marks its range and zooms in on it with
a little context around it.

### Other ways

- The play button in the row plays the clip, even if automatic playback is off.
- Below the editor: **Play source** (only the range, if one is selected), **Play clip**,
  **Repeat** (clip in a loop), **Pause** and **Stop**.
- **Play with context** (**V**) plays the range from the source with 0.5 s before and after it.
  That way you notice if the attack or the tail is cut off.
- **Sequence** plays a list once through, **Endless** repeats it. If clips are marked, the
  marked ones play, otherwise all clips of the current view (all pages). Rejected clips are
  skipped. The round starts with the selected clip.

During a sequence the selection follows playback: **A**, **D** and **S** always apply to the
clip you are hearing.

### Filter and search the list

The tabs **All**, **Open**, **Accepted**, **Rejected**, **Deferred** and **With warning** filter
the list; the search field searches name and source. The counters are below. From 200 clips on,
you page through at the bottom with **Previous** and **Next**.

## 5. Make decisions

Every new clip is **Unreviewed**. After listening, you decide.

| Button | Key | Effect |
|---|---|---|
| **Accept** | A | is exported |
| **Reject** | D | is not exported, but stays in the list |
| **Defer** | S | still open, is not exported |

The buttons are in every row of the list, and below the editor for the selected clip. You can
change a decision at any time. The app does not check whether you have really listened; the
decision is your own statement.

### Warnings

A clean clip has no warning, and you can accept it directly. If it has warnings, you must tick
each one before **Accept** is possible. **All** ticks all warnings of a row, the **B** key
those of the selected clip. The ticks apply only to the current state: after a change to the
cut, you check again.

| Warning | Meaning | What you check |
|---|---|---|
| Fade overlaps the sound – check start and end | A fade or cut reaches into the signal. | Press **V**; move the edge or shorten the fade if needed. |
| Source reaches full scale – check for distortion | The recording reaches full scale. | Listen for crackle and distortion; otherwise reject. |
| DC offset present | The signal is not centred. | Listen for clicks; if needed **Remove DC offset**. |
| Mono mix cancels out parts of the sound | The channels work against each other. | Keep **Channels** on **Native**. |
| Very quiet | There is hardly any level after rendering. | Is the right range selected? Use **Peak target** if needed. |
| Extremely short | The cut is only a few samples long. | Extend the range or reject. |
| Listen to the loop seam | Appears on every loop. | Listen to several passes with **Repeat**. |
| Peak target not reached (gain limited to +12 dB) | The clip is quieter than wanted. | Is the level acceptable to you? |
| Level was reduced to avoid clipping | The whole clip is slightly quieter. | Listen briefly; if distorted, check the source. |

Warnings are hints, not a verdict on the sound. A clip without a warning can still be unusable.

### Several clips at once

1. Check rows, or choose **All filtered**. **Clear** removes the marks.
2. Press **Accept**, **Reject** or **Defer** above the list.
3. In the confirmation box, press **Confirm** or **Cancel**.

To accept several at once, all warnings of the marked clips must be ticked. Afterwards you see
how many were applied, skipped or ran into a conflict. **Undo** takes back the last bulk action
and reports for each clip whether that worked.

## 6. Cut and render individual ranges

### Adjust the cut of a clip

1. Select the clip. Its range is marked in the waveform.
2. Drag an edge with the mouse, or move it with the keys: **Q**/**W** move the start 1 ms
   earlier/later, **E**/**R** the end. With **Shift** it is 10 ms.
3. Check with **V** (**Play with context**) or Space. As long as **Changed, not rendered yet**
   is shown, you hear the new range from the source, without fades.
4. Press **Update cut** (**U**).

The clip keeps its name and gets a new revision. The new revision is **Unreviewed**: listen to
it and decide again. **Reset edges** discards the change as long as you have not updated yet.

### Cut a new clip

1. Select a source and drag out a range in the waveform.
2. If you like, enter a **Prefix** and **Base name**. Without a base name the clip is named
   after the assigned request, otherwise after the source file, for example `door_v003.wav`.
3. **Render clip**.

The original is never changed. A cut can be at most 5 minutes long.

**Clear range** below the waveform removes the range, **Back to last clip** brings back the
most recently rendered range. **Deselect clip** (next to **Defer** below the editor) only
clears the clip selection; the range stays marked.

### Work with the waveform

- Dragging on an empty area selects a new range. **Shift** + drag also starts a new one inside
  the marked range.
- Dragging an edge changes start or end, dragging in the middle moves the range.
- Double-click plays the source from that point.
- **−**, **+** and **Full**, or **Ctrl** + mouse wheel, zoom. When zoomed in, the mouse wheel
  moves the view. The selection does not change.
- When the waveform has the focus: **+**, **−** and **0** zoom; when zoomed in, the left/right
  arrow keys, **Page Up/Down**, **Home** and **End** move the view.

### Type in times

The **Start** and **End** fields take your input on **Enter** or when you leave the field.
**Escape** discards it.

| Input | Means |
|---|---|
| `1.25` or `1,25 s` | seconds |
| `250 ms` | milliseconds |
| `1:02.5` | minutes and seconds |
| `48000 f` | frames of the source |

If a new start lies past the end, the whole range moves along with the same length.

### Format & render

Expand **Format & render**. The header line shows the current setting.

| Field | Choices | Default for hand-rendered clips |
|---|---|---|
| **Container** | WAV, FLAC | WAV |
| **Bit depth** | PCM16, PCM24 | PCM24 |
| **Sample rate** | Native, 48 kHz | 48 kHz |
| **Channels** | Native, Mono | Native |
| **Remove DC offset (mean per channel)** | on/off | off |
| **Fade in** | 0–30000 ms | 2 ms |
| **Fade out** | 0–30000 ms | 10 ms |
| **Peak target** | -60 to -3 dBFS, empty = off | empty |

- Each clip brings its own settings. What you change also becomes the default for new clips you
  render by hand.
- Changes only take effect with **Update cut** or **Render clip**.
- Fades are applied at the length you set. If they reach into the sound, the clip gets a
  warning. If the cut is shorter than both fades together, they are left out, also with a
  warning.
- The **Peak target** raises the level by 12 dB at most.

## 7. Change clips as a proposal

**Update cut** replaces the current revision at once. If you want to compare first, use
**Proposals** (below **Format & render**).

1. Select the clip and set the range you want in the editor.
2. Open **Proposals**. Under **Target**, choose **Existing clip** (or **New clip**, then the
   **Base name** is required).
3. **Render proposal** and check it with **Play**.

For every open proposal you have three options.

- **Apply & accept** makes it the current revision and accepts it. You must tick the warnings
  first.
- **Apply only** makes it the current revision; it stays unreviewed.
- **Discard** leaves the existing revision unchanged.

Until then, nothing changes on the clip.

## 8. Create a loop clip

Select a source and open **Loop** at the top. (The **Repeat** button below the editor only
plays the selected clip in a loop.)

1. Fill in **Crossfade (ms, empty = automatic)** or leave it empty.
2. **Find loop** looks for the longest steady section (level within 6 dB). The automatic
   crossfade is about one eighth of the length, between 50 and 500 ms.
3. Look at the values: **Loop length**, **Jump at the seam** (rated **looks clean** or
   **may be audible – please listen**), **End/start similarity** and **Level**.
4. Under **Render (new clip)**, adjust **Start**, **End** and **Crossfade (ms, 0 = off)** if
   needed. The values then disappear; run the search again if you need them for the new
   settings.
5. **Base name (required)** (prefilled with the source name) and, if needed,
   **Prefix (optional)**.
6. **Render as new clip**.

The crossfade must be 0 or shorter than half the range. Loops are created at 48 kHz. The
crossfade holds the level at the seam, also for rain, cloth or room tone. Only you can hear
whether the loop sounds good: over several passes with **Repeat** (**L**).

## 9. Export

At the bottom right, **Export** shows the number of accepted clips. All accepted clips are
exported, regardless of filter and marks. The button is available as soon as a clip is accepted
or the project already has an export target.

In the dialog you set:

- **Target type** **Folder**: every export creates a new subfolder `foley-export-…` in the
  target.
- **Target type** **ZIP**: a ZIP file with the name from **ZIP file name** (prefilled
  `export.zip`). It must end in `.zip`, must not start with a dot and must not contain
  `\ / : * ? " < > |` or control characters.
- **Target type** **Managed**: a target folder that always holds the current state of your
  approved sounds. Earlier revisions move to the **Work folder**. Both folders must be on the
  same drive and must not be the same or inside one another.
- **Mode** **Full**: all accepted clips. **Delta**: only what has changed since the last export
  to that target.

The target must not be inside the project folder. Target and target type of the last export are
already filled in.

Every sound file gets a description file next to it (`<name>.provenance.json`), plus a
`manifest.json` with the table of contents of the export.

How to export:

1. **Choose target**, and for **Managed** also **Choose work folder**.
2. **Preview**. With many clips a progress count runs along; **Cancel preview** stops it.
3. Check the list. Under **Will not be exported** you see the reason for each clip. For managed
   targets, **Will be removed from the target** lists what is no longer approved (the files
   stay in the work folder). **Show more** loads more of long lists.
4. For **Managed**, check **I have read and understood these notes**.
5. **Confirm export**. At the end you see the number of files and **verified**.

If the ZIP file already exists, nothing is overwritten. The dialog offers a free name with
**Use … instead**.

If you change target type, mode, target, ZIP name, work folder or the accepted clips after the
preview, you need a new preview.

You can update a managed folder even when no clip is accepted any more: that is how you remove
sounds you have withdrawn. Other files in the target are neither taken over nor overwritten.

Exported files and accepted clips stay usable after an app update. The preview then shows
**rendered with an earlier app version**.

## 10. Verify an export

Open the export dialog, choose the target and click **Verify export**. It checks

- for **Folder** the export just created, otherwise the newest one in the target,
- for **ZIP** the file with the name entered,
- for **Managed** the target folder.

The result is **All good**, or it names the problems per file, such as **File is missing** or
**Content was modified**. Additional files in the folder are listed but are not an error.

### Interrupted export

If an export was interrupted (crash, power failure), the app checks this itself: **Recovery**
appears at the bottom (only while the export is open), and the export dialog shows
**Interrupted export** at the target. Until that is resolved, you cannot make a new preview
there.

- **Folder and ZIP**: **Resolve interrupted export** finishes it if the files are complete and
  the approval still holds, otherwise it is discarded. If it cannot be resolved, **Discard
  interrupted export** appears as well.
- **Managed**: **Finish interrupted export** applies the completed state, **Roll back
  interrupted export** restores the previous files.

After that you make a new preview.

## 11. Close and reopen a project

**Close project** takes you back to the start screen. Sources, clips, decisions and requests
are saved continuously and are there again the next time you open the project.

Not saved are: a range you have not rendered yet, ticks you set without accepting afterwards,
and the list for **Undo**. The app remembers your settings (play automatically, advance after
decision, profile, format default, export type).

## 12. Requests and names

A request list says which sounds you need, how many of each, and what they should be called.
Open **Requests** at the top.

### Read in a list

1. Choose the format **JSON**, **TXT** or **Markdown** and paste the text.
2. **Preview** shows **ID**, **Name** and **Target** for each request, and whether the number is
   **in total** or **per source**. **Notes** name lines that were not understood.
3. If there are warnings, check **Warnings confirmed**.
4. **Apply**.

The simplest way is TXT with one request per line:

```
Door close, Count: 3
Footsteps gravel 8x
DOOR-02: Door open
```

Markdown works as a table with the columns `ID`, `Filename` and `Count`, JSON as a list with
`id`, `filename` and `expected_count`. One import holds 1 to 2000 requests. If you change the
text, you need a new **Preview**.

### Target and actual

The **Requests** table shows **Target**, **Acc.** (accepted), **Open** and **Missing** for each
request, and for counts per source also one line per source.

### Assign sources

If a source clearly matches a request (same name, or the request names the source file), it is
assigned automatically, and new clips are named after the request. So it is best to import the
list before detection. Under **Assignment** you see the status and reason.

By hand: click the row, enter the ID (empty = no request), **Assign**. If there are already
clips from this source, they keep their name and request unless you check **Move and rename
existing clips**.

### Change names

Under **Name prefix and individual names**:

- **Prefix for all names shown**: enter the prefix (for example `PK_SFX`), **Preview**,
  **Apply prefix**. With more than 200 clips this applies page by page.
- **Single clip**: without a prefix, **Preview**, change the name under **Custom name** and
  **Rename** (or **Enter**). The clip number and the extension stay.
- If some names cannot be assigned, **Skip these** skips them.

## 13. Limits

- **Quality.** Detection is a proposal, warnings are hints. You judge how good something
  sounds. Detection has been tried on synthetic recordings with known events, not on your
  material.
- **Lengths and amounts.** Source at most 60 minutes and 16 GiB, cut at most 5 minutes, at most
  500 files per import and 500 sources per batch. One detection run takes at most 1024 sounds
  per source. Folders are read up to 16 levels deep.
- **Locations.** Network paths, links and alternate data streams are not imported.
- **AI.** There is no AI source separation.
- **Status.** Source code under the MIT license, without a finished installer. FFmpeg and
  FFprobe are not included and are under their own licenses (see `docs/LICENSES.md`).

## 14. If something goes wrong

Messages appear as a notice at the bottom or directly in the affected area. Where there is an
error code, it is shown when you hover over the message.

### Import and detection

| Message | What you do |
|---|---|
| No individual sounds found. For steady sounds, choose the “Texture” profile. | Try the **Texture** profile or cut by hand. |
| The audio track is longer than 60 minutes. | Split the file first. |
| The file is larger than 16 GiB. | Split the file or export only the audio. |
| The file has no audio track. | Choose the right file. |
| This file format is not supported. | Convert to WAV or another format from section 2. |
| FFmpeg took too long. / Reading the audio track took too long. | End other load and try again, in a batch with **Retry**. |
| Not enough free memory. | Close other programs, then **Retry**. |
| Not enough free disk space. / The disk is full. | Free up space, then **Retry**. |
| The source file was not found. / … was modified. | For referenced sources, put the original back or import again. |

### Batch interrupted

Open **Batch** at the top, click the batch marked **Interrupted** under **Batch history** and
press **Retry**. Finished sources are kept. A paused batch continues with **Resume**. A
cancelled batch cannot be retried; start a new one instead.

### Decisions and names

| Message | What you do |
|---|---|
| All warnings must be confirmed before accepting. | Tick every warning. |
| The clip has changed in the meantime. | The list has been refreshed; decide again. |
| The new cut was rendered but not applied. | Apply it under **Proposals**. |
| This name is already taken. / The name is already used by another clip. | Choose another name or a prefix. |
| An interrupted export is using this clip under its current name. | Recover the export first (section 10). |

### Export blocked

The preview shows the reason under **Will not be exported**.

| Reason | What you do |
|---|---|
| The current revision has not been accepted yet. | Listen to the clip and accept it. |
| Unconfirmed warning: … | Tick the warning and accept again. |
| Same name as … / In the target, this name already belongs to … | Rename one of the clips. |
| The file in the target has changed since the last export. | Back up the changed file, then choose another target. |
| The target already contains an unrelated file with this name. | Move the file away or rename the clip. |
| The audio file did not pass verification. | Render the cut again and accept it. |

Other messages on export:

- **The target contains a manifest.json that was modified or belongs to something else.** Move
  the file or choose another target.
- **This target folder is managed by another project.** Choose a separate folder.
- **The target is currently in use by another program.** Close the program (also the Explorer
  preview or a DAW) and try again.
- **The preview is out of date.** / **The approval has changed.** Make a new preview.

### Other

- **The audio engine is not responding** or **The connection to the audio engine was lost**:
  restart the app.
- **The audio engine did not respond in time. The outcome is unknown**: refresh the list and
  check before you repeat it.
- **The project is open in another instance of the app**: close the other window.

## 15. Keyboard

The shortcuts work as long as no input field or drop-down has the focus and no dialog or
confirmation box is open. A short version is shown below the editor.

| Key | Effect |
|---|---|
| Space | pause or resume; if nothing is playing, play the clip (the range, if the cut was changed) |
| Down / Right arrow | next clip |
| Up / Left arrow | previous clip |
| A / D / S | accept / reject / defer |
| B | tick or untick all warnings of the clip |
| Q / W | start 1 ms earlier / later |
| E / R | end 1 ms earlier / later |
| Shift + Q, W, E, R | the same in 10 ms steps |
| U | update cut |
| V | play with context |
| L | repeat the clip (listen in a loop) |
| Ctrl+Z | undo the last decision |
| Escape | stop playback; in dialogs, close the dialog if nothing is playing |
| Enter | toggle the checkbox that has the focus |

Space always controls playback, even when a button or checkbox has the focus. When held down,
only the arrow keys and Q, W, E, R repeat.
