"""Window that shows who vouches for a site."""

from gi.repository import Gtk

from .widgets import box, as_dialog, label


def describe(certificate):
    """[(name, value)] for one Gio.TlsCertificate."""
    def day(moment):
        return moment.to_local().format("%-d %B %Y") if moment else ""

    names = [bytes(name.get_data()).decode("utf-8", "replace")
             for name in certificate.get_dns_names() or ()]
    return [(name, value) for name, value in (
        ("Issued to", certificate.get_subject_name() or ""),
        ("Issued by", certificate.get_issuer_name() or ""),
        ("Valid from", day(certificate.get_not_valid_before())),
        ("Valid until", day(certificate.get_not_valid_after())),
        ("For the sites", ", ".join(names[:12]) + (" …" if len(names) > 12 else ""))) if value]


class Certificate(Gtk.Window):
    def __init__(self, parent, view, domain):
        super().__init__(title=f"Certificate of {domain}", transient_for=parent, modal=True,
                         default_width=520, resizable=False, destroy_with_parent=True)
        known, certificate, _errors = view.get_tls_info()
        content = box(True, 10, margin_top=20, margin_bottom=24, margin_start=24, margin_end=24)
        while known and certificate:
            for name, value in describe(certificate):
                content.append(box(spacing=16, children=(
                    label(name, "muted", width_chars=12, yalign=0),
                    label(value, wrap=True, max_width_chars=48, hexpand=True))))
            certificate = certificate.get_issuer()
            if certificate:
                content.append(label("Vouched for by", "section", margin_top=8))
        if not known:
            content.append(label("This page has no certificate."))
        self.set_child(Gtk.ScrolledWindow(child=content, propagate_natural_height=True,
                                          max_content_height=560))
        as_dialog(self)
