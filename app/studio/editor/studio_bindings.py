"""Own a variable listener for exactly as long as its Tk control lives."""


def watch(widget, variable, callback):
    # A Tk variable trace is registered on the interpreter, independently
    # of the widget. Leaving the trace installed keeps the callback, dialog
    # and its image buffers alive even after the user closes the dialog.
    token = variable.trace_add('write', callback)

    def release(event):
        # A Toplevel also receives events from all of its descendants.
        if event.widget is widget:
            variable.trace_remove('write', token)

    widget.bind('<Destroy>', release, add='+')
