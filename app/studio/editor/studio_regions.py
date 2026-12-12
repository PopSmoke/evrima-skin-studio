"""Shortcuts for editing a single region without leaving the canvas."""
import copy
import json
import re
import tkinter as tk
from skin_document import SLOTS, as_hex, hex_color
from skin_workflow import parse_slot


def editable(editor, slot):
    if slot != 'e':
        return True
    doc = editor.doc
    return (not doc['default_eyes'] and
            editor.assets.profiles[doc['species']]['eye']['kernel'] != 'source-texture')


def copy_color(editor, slot):
    if not editor.apply_controls():
        return
    color = editor.doc['colors'][slot]
    if slot == 'e' and not editable(editor, slot):
        color = editor.assets.defaults(editor.doc['species'])[slot]
    try:
        data = json.dumps(color, allow_nan=False)
        editor.root.clipboard_clear()
        editor.root.clipboard_append(data)
        editor.status.set(SLOTS[slot][0] + ' copied as exact RGBA.')
    except tk.TclError:
        editor.status.set('The clipboard is unavailable. Try copying again.')


def clipboard_color(text, alpha):
    # A bare six-digit string is a hex swatch. Numeric arrays are linear
    # game values, so never round-trip them through the display color.
    text = text.strip()
    if re.fullmatch(r'#?[0-9a-fA-F]{6}', text):
        if alpha:
            raise ValueError('Choose Paste RGB for a six-digit hex color.')
        return hex_color(text)[:3]
    values = parse_slot(text)
    if alpha and len(values) != 4:
        raise ValueError('Paste RGBA needs four numbers. Use Paste RGB for three.')
    return values


def change(editor, slot, operation, other=None):
    if not editor.apply_controls() or not editable(editor, slot):
        return
    doc = copy.deepcopy(editor.doc)
    colors = doc['colors']
    try:
        if operation == 'swap':
            if not editable(editor, other):
                return
            # Swapping color should leave each material's alpha in place.
            colors[slot][:3], colors[other][:3] = colors[other][:3], colors[slot][:3]
        elif operation == 'reset':
            colors[slot][:3] = editor.assets.defaults(doc['species'])[slot][:3]
        elif operation in ('rgb', 'rgba'):
            alpha = operation == 'rgba'
            color = clipboard_color(editor.root.clipboard_get(), alpha)
            count = 4 if alpha else 3
            colors[slot][:count] = color[:count]
        else:
            raise ValueError('Unknown region command.')
        editor.commit(doc, show_design=True)
    except (tk.TclError, ValueError, TypeError, OverflowError, RecursionError):
        editor.status.set('Paste four finite numbers for RGBA.' if operation == 'rgba' else
                          'Use a six-digit hex color or three or four comma-separated finite numbers.')


def popup(editor, slot, event):
    if editor.root.grab_current() is not None or not editor.apply_controls():
        return 'break'
    # Keep one menu alive until the next popup. Some Tk builds dispatch
    # the selected command just after the native popup returns.
    prior = getattr(editor.workspace, 'region_menu', None)
    if prior is not None:
        prior.destroy()
    menu = editor.workspace.region_menu = tk.Menu(editor.root, tearoff=False)
    try:
        available = editable(editor, slot)
        state = 'normal' if available else 'disabled'
        menu.add_command(label='Copy exact RGBA', command=lambda: copy_color(editor, slot))
        menu.add_command(label='Paste RGB (keep alpha)', state=state,
                         command=lambda: change(editor, slot, 'rgb'))
        menu.add_command(label='Paste RGBA', state=state,
                         command=lambda: change(editor, slot, 'rgba'))
        menu.add_separator()
        swap = tk.Menu(menu, tearoff=False)
        for key in editor.workspace.region_buttons:
            if key == slot or not editable(editor, key):
                continue
            name = SLOTS[key][0]
            code = as_hex(editor.doc['colors'][key])
            swap.add_command(label=f'{name}    {code}',
                             command=lambda k=key: change(editor, slot, 'swap', k))
        menu.add_cascade(label='Swap RGB with', menu=swap, state=state)
        menu.add_command(label='Restore original RGB', state=state,
                         command=lambda: change(editor, slot, 'reset'))
        menu.add_separator()
        lock = editor.workspace.locks[slot]
        menu.add_checkbutton(label='Keep during quick palettes and shuffle', variable=lock)
        if event.keysym == 'F10':
            menu.tk_popup(event.widget.winfo_rootx(), event.widget.winfo_rooty()+event.widget.winfo_height())
        else:
            menu.tk_popup(event.x_root, event.y_root)
    except tk.TclError:
        menu.destroy()
        editor.workspace.region_menu = None
        editor.status.set('The color menu could not open. Try again.')
    return 'break'
