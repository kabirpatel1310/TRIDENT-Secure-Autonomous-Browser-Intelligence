"""Runner-owned references to observed controls in one Playwright page."""

from secrets import token_urlsafe

from playwright.sync_api import ElementHandle, Error, JSHandle, Page


_CAPTURE = """element => {
    if (!element.isConnected || element.ownerDocument !== document) {
        throw new Error("control is outside the current document");
    }
    return {element, observedDocument: document};
}"""

_SUBMIT_DESTINATION = """({element, observedDocument}) => {
    if (document !== observedDocument || !element.isConnected ||
        element.getRootNode() !== document || element.matches(":disabled") ||
        element.closest("[inert], [onclick]") ||
        element.matches("[popovertarget], [commandfor], [command]")) {
        return null;
    }
    const submitter = (element instanceof HTMLButtonElement && element.type === "submit") ||
        (element instanceof HTMLInputElement && ["image", "submit"].includes(element.type));
    if (!submitter) return null;

    // The DOM form owner also accounts for a button's explicit form attribute.
    const form = element.form;
    if (!(form instanceof HTMLFormElement) ||
        Element.prototype.closest.call(form, "[onsubmit]")) return null;

    // A form can contain controls named "action", "method", or even "getAttribute".
    const attr = (node, key) => Element.prototype.getAttribute.call(node, key);
    const method = attr(element, "formmethod") ?? attr(form, "method") ?? "get";
    if (method.toLowerCase() === "dialog") return null;
    const target = attr(element, "formtarget") ?? attr(form, "target");
    const baseTarget = document.querySelector("base[target]")?.getAttribute("target");
    if ((target || baseTarget || "_self").toLowerCase() !== "_self") return null;

    const action = attr(element, "formaction") ?? attr(form, "action");
    // HTML uses the document URL for an absent or empty action, even with <base>.
    return [action ? new URL(action, document.baseURI).href : document.URL, method.toUpperCase()];
}"""


class PageControls:
    """The trusted runner creates one registry for each task page."""

    def __init__(self, page: Page):
        self._page = page
        self._references: dict[str, JSHandle] = {}

    @property
    def current_url(self) -> str:
        return self._page.url

    def capture(self, element_handle: ElementHandle) -> str:
        """Bind the observed element and document to an opaque reference."""
        if element_handle.owner_frame() != self._page.main_frame:
            raise ValueError("control must belong to this page's main frame")
        observed = self._page.evaluate_handle(_CAPTURE, element_handle)
        control_id = token_urlsafe(24)
        self._references[control_id] = observed
        return control_id

    def resolve_submit(self, control_id: str) -> str | None:
        form = self.resolve_form(control_id)
        return form[0] if form else None

    def resolve_form(self, control_id: str) -> tuple[str, str] | None:
        """Inspect the same node and effective method without activating it."""
        observed = self._references.get(control_id)
        if observed is None:
            return None
        try:
            form = self._page.evaluate(_SUBMIT_DESTINATION, observed)
            return tuple(form) if form else None
        except Error:
            # Navigation, a closed context, or an unresolvable action invalidates the read.
            return None
