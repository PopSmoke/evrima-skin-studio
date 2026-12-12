"""Small, cancellable previews shared by the picker and collection window."""
import time
from studio_inspect import auxiliary_material
from studio_camera import preview_camera


class PreviewRequest:
    """One in-flight bake plus the most recent pending request.

    Never access Tk or OpenGL on the material worker. In particular, a
    running bake can outlive a closed dialog and must have no UI callbacks.
    """
    def __init__(self, editor, display, failed):
        self.editor, self.display, self.failed = editor, display, failed
        self.timer = self.future = self.pending = None
        self.revision = 0
        self.closed = False
        self.last_stream = self.job_stream = self.refine = None
        self.last_input = 0.

    @property
    def busy(self):
        return any(x is not None for x in (self.timer, self.future, self.pending))

    def request(self, document, resolution=256, frame=None, delay=85, stream=None):
        if self.closed:
            return
        self.revision += 1
        now = time.monotonic()
        dragging = stream is not None and stream is self.last_stream and now-self.last_input < .13
        self.last_input, self.last_stream = now, stream
        self.pending = (document, resolution, frame, stream, dragging)
        if self.future is None:
            if self.timer is not None:
                # Throttle a drag rather than restarting a debounce timer
                # on every pixel. This also bounds the amount of queued work.
                if dragging:
                    return
                self.editor.root.after_cancel(self.timer)
            self.timer = self.editor.root.after(delay, self.start)

    def start(self):
        self.timer = None
        if self.closed or self.editor.closed or self.pending is None:
            return
        doc, resolution, self.frame, self.job_stream, dragging = self.pending
        self.pending = None
        self.job = self.revision
        self.refine = None
        if dragging and resolution > 256:
            self.refine = (doc, resolution, self.frame, self.job_stream, False)
            resolution = 256
        assets = self.editor.assets
        need_shape = self.frame is None
        # A full-detail picker edit uses the same model and texture grids
        # as the editor. Share its read-only samples. Applying this exact
        # color can then reuse the completed material. Thumbnail and draft
        # jobs stay on the smaller secondary cache to avoid evicting it.
        use_editor_cache = not need_shape and resolution == self.editor.render_quality

        def bake():
            material = (assets.material(doc, resolution) if use_editor_cache else
                        auxiliary_material(assets, doc, resolution))
            if need_shape:
                shape = assets.shape(doc)
                return material, assets.mesh, shape['points']
            return material, None, None

        self.future = self.editor.pool.submit(bake)
        self.timer = self.editor.root.after(16, self.poll)

    def poll(self):
        self.timer = None
        e = self.editor
        if self.closed or e.closed:
            return
        if not self.future.done():
            self.timer = e.root.after(16, self.poll)
            return
        completed, self.future = self.future, None
        latest = self.job == self.revision
        # Only continuous color changes on the very same held frame may
        # show an intermediate result. A resize or reset ends that stream.
        moving = self.job_stream is not None and self.job_stream is self.last_stream and self.pending is not None
        if latest or moving:
            try:
                material, mesh, points = completed.result()
                if self.frame is None:
                    size = (660, 294)
                    camera = preview_camera(points, points, -74, 8, *size, .92)
                else:
                    mesh, points, camera, size = self.frame
                if self.frame is not None:
                    image=e.scene.render(e.renderer,mesh,material,points,camera,size)
                else:
                    image=e.renderer.draw(mesh, [], camera, *size, models=[(material, points)])
                if e.renderer._surface_error:
                    raise ValueError(str(e.renderer._surface_error))
            except Exception as exc:
                if latest:self.failed(str(exc))
            else:
                self.display(image)
        if self.pending is not None and not self.closed:
            self.start()
        elif latest and self.refine is not None and not self.closed:
            self.pending, self.refine = self.refine, None
            self.timer = e.root.after(55, self.start)

    def invalidate(self):
        self.revision += 1
        self.job_stream = self.last_stream = self.refine = None
        self.pending = None
        if self.timer is not None and self.future is None:
            self.editor.root.after_cancel(self.timer)
            self.timer = None

    def close(self):
        self.closed = True
        self.job_stream = self.last_stream = self.refine = None
        # Bound methods retain their owning dialog. Break that cycle while
        # Tk is still on the UI thread, before the next worker-side GC.
        self.display = self.failed = None
        self.frame = None
        self.pending = None
        if self.timer is not None:
            self.editor.root.after_cancel(self.timer)
        if self.future is not None:
            self.future.cancel()
        self.timer = self.future = None
