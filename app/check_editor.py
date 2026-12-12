"""Local smoke tests using Studio's own renderer. No designs or files are opened."""
import argparse
import copy
import json
import os
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[1]


def require(condition, description):
    if not condition:
        raise RuntimeError(description)


def ready(editor, errors, *, picker=None, timeout=90):
    """Wait for the actual Tk callbacks, including any queued thumbnail work."""
    deadline = time.monotonic() + timeout
    strip = editor.workspace.strip
    inspect = editor.workspace.inspect
    while True:
        editor.root.update()
        if errors:
            raise RuntimeError(errors[0])
        work = (editor.pending, editor.future, editor.poll_id, editor.hex_pending,
                strip.timer, strip.future, inspect.task, inspect.timer)
        if not any(work) and not (picker and picker.request.busy):
            break
        if time.monotonic() > deadline:
            raise RuntimeError('Preview timed out. ' + editor.status.get())
        time.sleep(.01)
    require(editor.image is not None and editor.render_generation == editor.generation,
            editor.status.get())
    require(not editor.renderer._surface_error, 'The graphics driver could not render this material.')


def check_colors(editor, errors):
    from skin_document import export_skin
    from studio_export import design_card

    saved = copy.deepcopy(editor.doc)
    original = editor.image.tobytes()
    preview = editor.pick('b')
    require(preview is not None, 'Cannot open the body color picker.')
    preview.hex_text.set('#41AEB2')
    ready(editor, errors, picker=preview)
    require(editor.doc == saved, 'A live edit changed the working design.')
    require(preview.preview_frame is not None, 'No temporary color preview.')
    expected = preview.preview_frame.tobytes()
    require(expected != original, 'The test color did not change the model.')
    preview.apply()
    ready(editor, errors)
    require(editor.image.tobytes() == expected, 'Applied skin differs from the held preview.')
    editor.undo()
    ready(editor, errors)
    require(editor.doc == saved and editor.image.tobytes() == original, 'Undo did not restore the design.')

    picker = editor.pick('f', raw=True)
    picker.raw[0].set('-0.35')
    picker.cancel()
    ready(editor, errors)
    require(editor.doc == saved, 'Cancel changed a color.')
    editor.workspace.inspect.start('split')
    ready(editor, errors)
    require(editor.workspace.inspect.before is not None, 'Original material comparison unavailable.')
    editor.workspace.inspect.clear()
    colors = export_skin(saved, editor.assets.defaults(saved['species']))
    require(json.loads(json.dumps(colors, allow_nan=False)) == colors, 'Skin JSON round trip failed.')
    card = design_card(editor)
    require(card.size == (1920, 1080), 'Unexpected card dimensions.')
    print('PASS  Preview, color edits, Apply, Undo, Cancel, comparison, JSON and card.', flush=True)


def check_scenes(editor, errors):
    """Check a staged frame against an unaltered model at exactly the same pose."""
    import numpy as np
    from studio_scene import depth_mask
    panel = editor.workspace.scenes
    saved = copy.deepcopy(editor.doc)
    require(panel.update(name='Fern hollow'), 'Cannot load the forest backdrop.')
    ready(editor, errors)
    picture = editor.image
    raw = editor.renderer.draw(editor.render_mesh, [], editor.last_camera, *picture.size,
                               models=[(editor.material, editor.last_points)])
    mask = np.asarray(depth_mask(editor.renderer, picture.size)) > 0
    require(mask.any() and not mask.all(), 'Model depth is unavailable.')
    require(np.array_equal(np.asarray(raw)[mask], np.asarray(picture)[mask]),
            'Backdrop changed model colors.')
    panel.check_gray()
    ready(editor, errors)
    require((np.asarray(editor.image)[~mask] == 119).all(), 'Neutral background failed.')
    panel.check_gray()
    ready(editor, errors)
    require(editor.doc == saved and picture.tobytes() == editor.image.tobytes(),
            'Returning from gray changed the image or design.')
    cutout = editor.scene.portrait(editor, (640, 360), cutout=True)
    require(cutout.getchannel('A').getextrema() == (0, 255), 'Cutout has no silhouette.')
    panel.reset()
    ready(editor, errors)
    print('PASS  Forest, model colors, gray comparison and transparent portrait.', flush=True)


def check_catalog(editor, errors):
    """Check every available pattern once. No cache is written to disk."""
    from skin_document import new_document
    version = json.loads((ROOT/'app/version.json').read_bytes())
    total = 0
    for species in sorted(editor.assets.profiles):
        design = new_document(species, editor.assets.defaults(species))
        editor.commit(design, show_design=True)
        ready(editor, errors)
        strip = editor.workspace.strip
        require(len(strip.photos) == len(editor.pattern_indices) > 0,
                'Some pattern previews failed for ' + species)
        total += len(strip.photos)
        print('PASS ', species, len(strip.photos), flush=True)
    require(len(editor.assets.profiles) == version['models'] and total == version['pattern_choices'],
            'Catalog totals do not match version.json.')
    print('PASS ', total, 'pattern previews', flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--catalog', action='store_true', help='Also check thumbnails for every species.')
    parser.add_argument('--quiet', action='store_true', help='Close the command window without waiting.')
    options = parser.parse_args()
    os.environ['TCL_LIBRARY'] = str(ROOT/'runtime/tcl/tcl8.6')
    os.environ['TK_LIBRARY'] = str(ROOT/'runtime/tcl/tk8.6')
    sys.path.insert(0, str(ROOT/'app/studio/editor'))
    from skin_editor import SkinEditor, tk

    print('Checking Skin Studio with the bundled runtime and graphics driver.', flush=True)
    errors = []
    root = tk.Tk()
    root.report_callback_exception = lambda kind, error, trace: errors.append(str(error))
    # Hidden sessions start with clean defaults. They neither load workspace
    # preferences nor open the user's projects, presets or skin collection.
    editor = SkinEditor(root, visible=False)
    try:
        editor.idle_playing.set(False)
        ready(editor, errors)
        # A withdrawn window can finish its first render at the minimum
        # canvas size before Tk resolves the layout. Refit before comparing.
        editor.root.update_idletasks()
        require(editor.draw(), 'Could not draw the settled workspace.')
        ready(editor, errors)
        check_colors(editor, errors)
        check_scenes(editor, errors)
        if options.catalog:
            check_catalog(editor, errors)
    finally:
        editor.close(force=True)


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        print('Editor check failed.', str(exc))
        print('Run Verify-Installation.cmd and check that OpenGL is available.')
        raise SystemExit(1)
