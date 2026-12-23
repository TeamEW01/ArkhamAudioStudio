# Arkham Audio Studio

One program for the whole AbdAshes audio-modding workflow for **Batman: Arkham Origins, City and Knight**.
It asks which game you want, then guides you step by step (left sidebar). 15 languages built in.

## Get the .exe (one time, ~2 minutes)
1. Double-click **build_exe.bat** (needs internet once for pip packages) (installs Python via winget if missing, then builds).
2. Your program is `dist\ArkhamAudioStudio.exe` - a single file, move it anywhere.
No Python? `run_from_source.bat` also works once Python is installed.

## What YOU provide (the program cannot invent these)
| What | Where it is used |
|---|---|
| The game installed (its `.wad` files) | step 2 + 3 (auto-detect or Browse) |
| **Wwise** (free, audiokinetic.com) | converts audio to game format - the program drives it automatically, you never open it |
| `hashlist.txt` from ID-Daemon's extractor (optional) | real sound names instead of hash codes |
| Your own audio | step 5 |
| For cutscene voices only: UPK Explorer | step 7 (extracts / re-imports `.akbank`) |

The program installs the sound decoder (vgmstream) itself (Tools & files -> Install).
QuickBMS is **not needed**: its scripts' logic (WAD layout, WEM scan, padded re-import) is built in.

## Which Wwise version?
Each game needs its own Wwise version. The tool shows it, picks a matching install automatically and warns if another one is selected.

| Game | Wwise | Build | Bank version | Download (third-party copies, not from Audiokinetic - scan before running) |
|---|---|---|---|---|
| Arkham City | 2010.3.3 | 3773 | 56 | https://www.saintsrowmods.com/files/Wwise_v2010.3.3.zip |
| Arkham Origins | 2012.2.1 | 4427 | 72 | https://www.saintsrowmods.com/files/Wwise_v2012.2_build_4419.zip |
| Arkham Knight | 2013.2.9 | 4872 | 88 | https://www.nexusmods.com/witcher3/mods/3234 |

Notes:
- The scan reads the bank version from your own game files and shows it on *Tools & files*. If it differs from the table, go by your files.
  Public Wwise version lists put bank 56 at Wwise 2011.1, not 2010.3, so check City after scanning.
- The Origins download is build 4419, the listed build is 4427 (same 2012.2 series).
- All three use `WwiseCLI.exe`, which cannot create projects: the tool asks once per game for a `.wproj` made in that version.
- Automatic conversion is unverified with these versions, especially 2010.3. If it fails, use *Manual* mode.
- Older Wwise syntax (verified against a real Wwise 2018.1.11 log): `-ConvertExternalSources Windows <list.wsources> -ExternalSourcesOutput <folder>`.
- If automatic mode fails, the error shows the exact command and Wwise's own output; *Manual* mode is the fallback.

## The workflow
1. Pick game -> 2. Tools check -> 3. Scan WADs (once) -> 4. Search sounds, export WAV, edit (keep names!)
-> 5. Import: converts, picks the best quality that fits the original size, pads to the exact size
-> 6. Build (safe copy / replace with backup / Knight DLC folder) -> 7. Cutscene fix if voices are silent.

Auto-fit tries stereo->mono, 32->11 kHz and Medium->Low quality until your file fits; if it never does it tells you
the maximum length in seconds (or trims it for you if you tick "Trim too-long audio").
All data (exported WAVs, backups, index, downloaded tools) lives in `%USERPROFILE%\ArkhamAudioStudio\<game>\` by default.
On the Start page you can move it anywhere (another drive, or next to the program for a portable setup);
the tool can copy your existing data over, and remembers the choice.

## Mod Launcher (play mods made by you or the community)
Sidebar -> **Mod Launcher**. Mods live in the library (`audio_mods\<Game name>\<Mod name>\*.wad`, inside your data folder), e.g.
`audio_mods\Batman Arkham City\Batman Who Laughs\`. Add mods with *Add mod folder / zip*, or copy folders in yourself; *Import my built mods*
brings in what the "safe copy" build option made. Select a mod and press **Install** or **Play**.
- Only **one** audio mod is active at a time (the games load one WAD per name): installing another uninstalls the first.
- **No guessing of folders:** every mod WAD is matched to your game's own WAD by name + exact size + file-table fingerprint, so it can only be
  installed over the file it was made from. A mod made for another game version is refused, and nothing is touched.
- The original is backed up (once) before it is replaced; **Uninstall / restore originals** puts back the exact original and also repairs after a crash.
- **Install method is chosen per game** (rules from the reference files you provided):
  - *Arkham City*: direct overwrite of the WAD in `BmGame\CookedPCConsole\SFX` / `English(US)` with backup (DLC folders do not work there).
  - *Arkham Origins*: the mod is added **into the existing highest-priority DLC folder `SinglePlayer\DLC\277830`**
    (`...\277830\Content\BmGame\CookedPCConsole\SFX|English(US)\<same file name>.wad`). If `277830` is missing, the highest numbered DLC folder is used.
    That folder is an official one, so the tool never deletes it: uninstall removes only the files this tool added (and empty folders it created);
    a same-name file that was already there is backed up first and put back. A checkbox offers direct WAD replacement as a fallback.
  - *Arkham Knight*: your own `DLC\z_<Mod>\Content\BmGame\CookedPCConsole\SFX|English(US)\` folder - base files untouched; uninstall deletes that folder.
  Both DLC methods leave the base game's own WAD files unchanged. Where the two reference files disagreed about Origins, the instruction to use `277830` was followed.
- **Share mods as tiny patches** (*Export as small patch* / *Import patch*): a mod made with this tool only changes bytes inside the WAD, so the patch holds
  just the changed ranges (KB-MB instead of a full multi-GB WAD). The importer rebuilds the full WAD from the **user's own original** and verifies it with a SHA-1;
  a different game version is refused. (Same idea as xdelta/bsdiff, built for this case.)
- The same DLC layout is used by the **Build** page's "Install as a DLC audio mod" option (Knight).
- **Play** starts the game through Steam (when installed there) or by its .exe. Both launch methods are best-effort - if it fails the tool says so and the mod is still installed.
"Create audio mod" (steps 1-7) is unchanged.

## Artwork
`assets/background.jpg` is the window background; `cover_origins.jpg`, `cover_city.jpg`, `cover_knight.jpg` are the game icons.
This is Batman artwork belonging to its owners; consider that before sharing builds. To use other pictures, put files with the
same names into an `assets` folder next to the program or in your data folder. `make_art.py` only draws the app icon.

## Quality (what 'best possible' means here)
Every sound has a fixed-size slot in the game files, so the tool gets the best quality *that fits*:
it tries Vorbis High first, prefers a lower sample rate over Vorbis Low, trims silence at the end, matches your
loudness to the original, and after building decodes every written sound from the finished WAD to verify it.
If it had to reduce quality it tells you how long the audio may be for better quality - shorter audio = better sound.

## Safety & helper features
- **Diagnostics report** (Help page): one file with versions, tool paths, the last Wwise/vgmstream commands and the log. Send it when something fails.
- **Compare original / mine** (Import page): plays the real original, then your finished WEM, before you build.
- **Revert selected to original** (Find page): undo single sounds without touching the rest of your mod.
- **Mod packs** (Build page): export only your sounds as `.aaspack`; the importer checks every sound against the receiver's own original game data.
- **Game-update guard**: warns (and asks before building) if the game's WAD files changed since you scanned them.
- **Logs**: `logs\session_*.log` for every run and `logs\crash.log` for unexpected errors, in the data folder.

## Add a language
Copy `lang\_TEMPLATE.json` to `lang\xx.json`, translate the values, put the `lang` folder next to the exe.
Missing keys fall back to English.

## Honest status
Tested here with synthetic WAD/bank files in both layouts (AO/AC and AK), the fitting engine with a stand-in
for Wwise, the GUI, all 15 language files, and a packaged build. **Not tested** with real game files or a real
Wwise (not available to me): the Wwise command line (`WwiseConsole convert-external-source`) and the
cutscene `.akbank` patcher are written to spec but unverified - use "Test" next to Wwise first, and
"Manual" Wwise mode is the fallback. Keep the safe-copy build mode until a first mod works in-game.
