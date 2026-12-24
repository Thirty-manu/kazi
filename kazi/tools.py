"""Jobs for whoever runs the site. Called by online.sh."""
import secrets
import sys

from werkzeug.security import generate_password_hash

from . import companies, create_app, db


def show_companies():
    for c in companies.everyone():
        print(f"{c['id']:>4}  {c['created_at'][:10]}  {c['logins']:>3} logins  {c['name']}")


def reset(email):
    company = companies.of(email)
    if not company:
        sys.exit("No account has that email.")
    db.use(company)
    password = secrets.token_urlsafe(9)
    db.run("""UPDATE users SET password_hash = ?, must_change_password = 1, session_no = session_no + 1
              WHERE email = ?""", generate_password_hash(password), email)
    db.get_db().commit()
    print(f"New password for {email}: {password}")
    print("Kazi asks for a new one at the next login.")


if __name__ == "__main__":
    with create_app().app_context():
        if sys.argv[1:2] == ["reset"] and len(sys.argv) == 3:
            reset(sys.argv[2])
        else:
            show_companies()
