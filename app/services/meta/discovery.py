"""Find your Page id and Instagram id from the token, so you never have to dig for them. Read-only."""

from dataclasses import dataclass, field

from app.services.meta.graph import GraphClient, GraphError

FIELDS = "id,name,instagram_business_account{id,username}"


@dataclass
class Discovery:
    identity: dict | None = None  # who the token belongs to: {id, name}
    pages: list[dict] = field(default_factory=list)  # {id, name, instagram: {id, username} | None}
    instagram_accounts: list[dict] = field(default_factory=list)  # {id, username}
    permissions: list[str] | None = None  # None means Meta did not say
    notes: list[str] = field(default_factory=list)


def _page(item: dict) -> dict:
    ig = item.get("instagram_business_account")
    return {
        "id": str(item.get("id", "")),
        "name": item.get("name", ""),
        "instagram": {"id": str(ig["id"]), "username": ig.get("username", "")} if ig and ig.get("id") else None,
    }


def discover(client: GraphClient) -> Discovery:
    """Ask Meta which Pages and Instagram accounts this token can reach. Never changes anything."""
    result = Discovery()

    try:
        me = client.get("me", {"fields": "id,name"})
        result.identity = {"id": str(me.get("id", "")), "name": me.get("name", "")}
    except GraphError as exc:
        result.notes.append(f"me: {exc}")

    for edge in ("me/accounts", "me/assigned_pages"):  # user tokens use the first, system users often the second
        try:
            data = client.get(edge, {"fields": FIELDS, "limit": 100}).get("data", [])
        except GraphError as exc:
            result.notes.append(f"{edge}: {exc}")
            continue
        known = {p["id"] for p in result.pages}
        result.pages += [p for p in map(_page, data) if p["id"] and p["id"] not in known]

    try:
        accounts = client.get("me/assigned_instagram_accounts", {"fields": "id,username", "limit": 100}).get("data", [])
        result.instagram_accounts = [{"id": str(a["id"]), "username": a.get("username", "")} for a in accounts if a.get("id")]
    except GraphError as exc:
        result.notes.append(f"me/assigned_instagram_accounts: {exc}")

    for page in result.pages:  # accounts reached through a Page count too
        ig = page["instagram"]
        if ig and ig["id"] not in {a["id"] for a in result.instagram_accounts}:
            result.instagram_accounts.append(ig)

    try:
        granted = client.get("me/permissions").get("data", [])
        listed = sorted(p["permission"] for p in granted if p.get("status") == "granted")
        # System user tokens often get an empty list here even though they can post.
        # An empty list tells us nothing, so it is treated as "Meta did not say".
        result.permissions = listed or None
    except GraphError as exc:
        result.notes.append(f"me/permissions: {exc}")

    if not result.pages:
        result.notes.append(
            "No Page was listed. With a system user token this is common even when everything is assigned. "
            "Type the Page id below and press 'Check these ids'."
        )
    if not result.instagram_accounts:
        result.notes.append(
            "No Instagram account was listed. Type the ids below and press 'Check these ids'. The Instagram account must be "
            "Professional, linked to the Page, and assigned to the system user."
        )
    return result


@dataclass
class IdCheck:
    page: dict | None = None  # {id, name}
    instagram: dict | None = None  # {id, username}
    instagram_from_page: dict | None = None  # the Instagram account Meta says is linked to this Page
    can_post_to_page: bool | None = None
    notes: list[str] = field(default_factory=list)


def check_ids(client: GraphClient, page_id: str, instagram_id: str = "") -> IdCheck:
    """Check ids you typed. Read-only. Works with system user tokens, which cannot always list their accounts."""
    result = IdCheck()
    if page_id:
        try:
            page = client.get(page_id, {"fields": "id,name,instagram_business_account{id,username}"})
            result.page = {"id": str(page.get("id", page_id)), "name": page.get("name", "")}
            ig = page.get("instagram_business_account")
            if ig and ig.get("id"):
                result.instagram_from_page = {"id": str(ig["id"]), "username": ig.get("username", "")}
        except GraphError as exc:
            result.notes.append(f"Page {page_id}: {exc}")
        else:
            try:  # can we act as the Page? (the token itself is never returned to the browser)
                result.can_post_to_page = bool(client.get(page_id, {"fields": "access_token"}).get("access_token"))
            except GraphError:
                result.can_post_to_page = False
            if result.can_post_to_page is False:
                result.notes.append("The token could not get a Page token. Check that the Page is assigned to the system user with full access.")
    if instagram_id:
        try:
            ig = client.get(instagram_id, {"fields": "id,username"})
            result.instagram = {"id": str(ig.get("id", instagram_id)), "username": ig.get("username", "")}
        except GraphError as exc:
            result.notes.append(f"Instagram {instagram_id}: {exc}")
    if page_id and result.page and not result.instagram_from_page:
        result.notes.append("This Page has no Instagram account linked. In Facebook: Page Settings > Linked accounts > Instagram.")
    elif result.instagram_from_page and instagram_id and result.instagram_from_page["id"] != instagram_id:
        result.notes.append(
            f"Meta says the Instagram account linked to this Page is @{result.instagram_from_page['username']} "
            f"({result.instagram_from_page['id']}), not the id you typed."
        )
    return result
