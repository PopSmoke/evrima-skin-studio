# Evrima Skin Studio

**1.14.0 Preview** · Windows x64 · Idle Edition

Design skins for 29 dinosaurs, check colors across 98 pattern and texture choices, and render a collection with consistent lighting and framing.

## Download and run

[Browse Windows releases](https://github.com/PopSmoke/evrima-skin-studio/releases) · [Previous release 1.4.1](https://github.com/PopSmoke/evrima-skin-studio/releases/tag/v1.4.1)

For **1.14.0 Preview**, look for `EvrimaSkinStudio-1.14.0-preview.zip` under release assets. Check the version before downloading. The green **Code** menu and GitHub's automatic source ZIPs omit the runtime and artwork.

1. Extract the entire Windows package to a new folder.
2. Run `Open-Skin-Studio.cmd`. Press **Ctrl+K** to choose a dinosaur.
3. Pick a pattern, select a color region and save your first project.

Upgrading from 1.4.1 requires the complete package. The small 1.14.0 update works only with an extracted 1.13.0 Preview. Keep your previous installation and projects until you have checked the new copy.

## Try the preview

| Goal | Where to start |
| --- | --- |
| Compare colors | Press **F4** to open Scene. Use **G** for a neutral gray background and **R** for the color reference strip. |
| Reuse a camera setup | In **Scene → Cinematic still**, press **Ctrl+B** to preview six compositions or browse saved presets. |
| Borrow markings | Select a design in **Library → Transfer colors**, review the regions and apply. Locks protect colors you want to keep. **Ctrl+Z** undoes the transfer. |
| Export a collection | Filter the Library, then choose **Batch render**. Review all matching designs, choose a destination and render. Use **Unfinished** to retry stopped or failed items in the same window. |
| Create a comparison | Select 2–12 designs and check **Contact sheet** for a labeled PNG with palette swatches. |

[Getting started](START-HERE.txt) · [What's new](Documentation/WHAT%20IS%20NEW.txt) · [Validation](Documentation/VALIDATION.txt)

## Verify the Windows package

The 1.14.0 preview is unsigned. Run `Get-FileHash -Algorithm SHA256 .\EvrimaSkinStudio-1.14.0-preview.zip` in PowerShell and compare the full hash.

```text
4e3f76777de45d0d1d9290fc7f2c02e3280c04157a81f1207c0289cc0b48b817
```

After extraction, run `Documentation\Verify-Installation.cmd` to check the installed files.

## Source and development

- [Editor and workflows](app/studio/editor) · [Renderer and materials](app/studio/rendering) · [Launcher](app/launch.py)
- [Development guide](DEVELOPMENT.txt) · [Maintenance](Documentation/MAINTENANCE.txt) · [Source checksums](SOURCE-MANIFEST.json)

## Credits and limitations

Created and directed by **Pops** (Discord **\_bruce.**). Development, research and testing assistance from **OpenAI Codex (AI)**.

Skin Studio is an independent tool. Game content belongs to its respective owners. Lighting and pattern previews can differ from the game. Some painted textures limit color editing. See [credits](Documentation/CREDITS.txt) and [third-party notices](Documentation/THIRD-PARTY-NOTICES.txt).
