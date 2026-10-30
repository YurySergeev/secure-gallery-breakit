def test_home_page_needs_login(client):
    response = client.get("/")
    assert response.status_code == 302
    assert response.headers["Location"] == "/login"


def test_login_page_loads(client):
    response = client.get("/login")
    assert response.status_code == 200
    assert b"Secure Gallery" in response.data
    assert b'name="csrf_token"' in response.data


def test_stylesheet_is_served(client):
    response = client.get("/static/css/style.css")
    assert response.status_code == 200


def test_unknown_page_uses_the_site_layout(client):
    response = client.get("/no-such-page")
    assert response.status_code == 404
    assert b"Secure Gallery" in response.data
