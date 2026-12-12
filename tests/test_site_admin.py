"""Households and sign-ins: household pages, roles, usage kept private, the admin log, invites, sign-out everywhere."""
from datetime import datetime, timedelta, timezone

from sqlmodel import Session, select

from app import auth, main
from app.db import Account, AdminLog, Invite, Membership, Profile, SignIn, User, engine_for, site_engine


def _make_user(name: str, owner: bool = False) -> User:
    with Session(site_engine) as s:
        found = s.exec(select(User).where(User.username == name)).first()
        if found:
            s.expunge(found)
            return found
        u = auth.create_user(s, name, "correct horse battery", owner=owner)
        u.totp_enabled = True
        s.add(u)
        s.commit()
        s.refresh(u)
        s.expunge(u)
        return u


def _house(name: str, admin: User | None = None) -> Profile:
    with Session(site_engine) as s:
        p = auth.create_profile(s, name, s.get(User, admin.id) if admin else None)
        s.refresh(p)
        s.expunge(p)
        return p


def _as(client, user: User):
    with Session(site_engine) as s:
        fresh = s.get(User, user.id)
        s.expunge(fresh)
    client.cookies.set(auth.COOKIE, auth.make_cookie(fresh))


def _owner(client) -> User:
    boss = _make_user("siteboss", owner=True)
    with Session(site_engine) as s:
        if not s.exec(select(Membership).where(Membership.user_id == boss.id)).first():
            auth.create_profile(s, "Boss home", s.get(User, boss.id))
    _as(client, boss)
    return boss


def _fresh(model, id_):
    with Session(site_engine) as s:
        row = s.get(model, id_)
        if row:
            s.expunge(row)
        return row


def test_make_owner_needs_the_name_typed_and_adds_rather_than_hands_over(client):
    boss = _owner(client)
    other = _make_user("ownercandidate")
    r = client.post(f"/site/users/{other.id}/owner", data={"confirm": "wrong"}, follow_redirects=False)
    assert "badownerconfirm" in r.headers["location"]
    assert not _fresh(User, other.id).is_owner
    client.post(f"/site/users/{other.id}/owner", data={"confirm": "OwnerCandidate"}, follow_redirects=False)
    assert _fresh(User, other.id).is_owner
    assert _fresh(User, boss.id).is_owner  # you stay an owner
    # an owner can't be deleted until they're no longer an owner
    r = client.post(f"/site/users/{other.id}/delete", follow_redirects=False)
    assert "ownerdelete" in r.headers["location"] and _fresh(User, other.id)
    client.post(f"/site/users/{other.id}/owner", follow_redirects=False)
    assert not _fresh(User, other.id).is_owner


def test_household_page_manages_members_and_logs_it(client):
    _owner(client)
    p = _house("Test Flat")
    alex = _make_user("alexflat")
    client.post(f"/site/profiles/{p.id}/members", data={"user_id": alex.id, "role": "admin"}, follow_redirects=False)
    with Session(site_engine) as s:
        m = s.exec(select(Membership).where(Membership.user_id == alex.id, Membership.profile_id == p.id)).one()
        mid = m.id
    assert m.role == "admin"
    # the only admin can't be made a viewer
    r = client.post(f"/site/members/{mid}", data={"role": "viewer"}, follow_redirects=False)
    assert "lastadmin" in r.headers["location"]
    sam = _make_user("samflat")
    client.post(f"/site/profiles/{p.id}/members", data={"user_id": sam.id, "role": "admin"}, follow_redirects=False)
    client.post(f"/site/members/{mid}", data={"role": "viewer"}, follow_redirects=False)
    assert _fresh(Membership, mid).role == "viewer"
    page = client.get(f"/site/households/{p.id}").text
    assert "alexflat" in page and "Viewer" in page and "Changed role" in page
    # the page is about the household clicked, not the one the owner is signed in to
    assert "<h1>Test Flat</h1>" in page and 'value="Test Flat"' in page and "Boss home</h1>" not in page
    client.post(f"/site/members/{mid}/delete", follow_redirects=False)
    assert _fresh(Membership, mid) is None
    with Session(site_engine) as s:
        actions = [e.action for e in s.exec(select(AdminLog).where(AdminLog.profile_id == p.id))]
    assert actions.count("Added to household") == 2 and "Removed from household" in actions


def test_owner_sees_usage_but_never_a_households_money(client):
    _owner(client)
    p = _house("Private House")
    with Session(engine_for(p.id)) as ps:
        ps.add(Account(id="acc_secret", name="Secret Savings Vault", balance_current=98765.43))
        ps.commit()
    for path in ("/site", f"/site/households/{p.id}"):
        page = client.get(path).text
        assert "Secret Savings Vault" not in page and "98,765" not in page and "98765" not in page
    assert "Last bank sync" in client.get(f"/site/households/{p.id}").text


def test_invites_are_listed_and_can_be_revoked(client):
    _owner(client)
    p = _house("Invite House")
    r = client.post(f"/site/profiles/{p.id}/invite", data={"role": "viewer", "note": "Gran"}, follow_redirects=False)
    assert "invited" in r.headers["location"]
    with Session(site_engine) as s:
        inv = s.exec(select(Invite).where(Invite.profile_id == p.id, Invite.used_at == None)).one()  # noqa: E711
    assert inv.role == "viewer"
    assert "Gran" in client.get("/site").text
    client.post(f"/site/invites/{inv.id}/delete", data={"back_to": str(p.id)}, follow_redirects=False)
    assert _fresh(Invite, inv.id) is None


def test_sign_out_everywhere_ends_their_sign_ins(client):
    _owner(client)
    pat = _make_user("patphone")
    before = _fresh(User, pat.id).session_version
    cookie = auth.make_cookie(_fresh(User, pat.id))
    main._note_seen(pat.id, None, cookie, "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) Safari/604.1")
    with Session(site_engine) as s:
        assert len(main._devices(s).get(pat.id, [])) == 1
        assert s.exec(select(SignIn).where(SignIn.user_id == pat.id)).first().device == "iPhone"
    client.post(f"/site/users/{pat.id}/signout", follow_redirects=False)
    assert _fresh(User, pat.id).session_version == before + 1
    with Session(site_engine) as s:
        assert main._devices(s).get(pat.id, []) == []
        assert auth.user_from_cookie(s, cookie) is None


def test_seen_marks_the_household_and_login_active():
    u = _make_user("activeone")
    p = _house("Busy House", u)
    main._note_seen(u.id, p.id, auth.make_cookie(_fresh(User, u.id)), "")
    assert _fresh(Profile, p.id).last_active_at and _fresh(User, u.id).last_seen_at


def test_idle_flag():
    now = datetime.now(timezone.utc)
    assert main._idle(now - timedelta(days=61), None)
    assert not main._idle(now - timedelta(days=5), None)
    assert main._idle(None, now - timedelta(days=90))  # never used, made long ago
    assert not main._idle(None, now - timedelta(days=3))


def test_deleting_a_household_needs_its_name(client):
    _owner(client)
    p = _house("Gone Soon")
    r = client.post(f"/site/profiles/{p.id}/delete", data={"confirm": "nope"}, follow_redirects=False)
    assert "badconfirm" in r.headers["location"] and _fresh(Profile, p.id)
    client.post(f"/site/profiles/{p.id}/delete", data={"confirm": "gone soon"}, follow_redirects=False)
    assert _fresh(Profile, p.id) is None
