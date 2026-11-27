"""Connect to MySQL and turn scary database errors into plain-English messages.

The password is only used to build the connection. It is never printed, logged or put in an error message.
"""

# MySQL error code -> friendly explanation
MESSAGES = {
    1045: "The username or password was not accepted. Check them and try again.",
    2003: "I could not reach the server. Check the host and port, and that MySQL is running.",
    2005: "I could not find a server with that host name. Check the address.",
    1049: "That database does not exist on this server. Check the name.",
    1044: "This account does not have permission for that. It needs the rights in the setup guide.",
    1142: "This account does not have permission for that. It needs the rights in the setup guide.",
    2013: "The connection timed out. Please try again.",
}


def friendly_db_error(exc):
    """Look up the MySQL error code inside a SQLAlchemy exception and return a friendly sentence."""
    orig = getattr(exc, "orig", None)
    code = None
    if orig is not None and getattr(orig, "args", None) and isinstance(orig.args[0], int):
        code = orig.args[0]
    msg = MESSAGES.get(code, "The database connection failed for an unexpected reason.")
    return msg + (f" (error code {code})" if code else "")


def validate_form(host, port, user, password, database):
    """Check the Connect form before trying the network. Returns a message, or None if all is fine."""
    fields = [("host", host), ("port", port), ("user", user),
              ("password", password), ("database", database)]
    missing = [n for n, v in fields if not str(v).strip()]
    if missing:
        return f"Please fill in: {', '.join(missing)}."
    if not str(port).strip().isdigit():
        return "The port must be a number (MySQL usually uses 3306; the Docker setup uses 3006)."
    return None


def server_version(engine):
    """MySQL version such as '8.4.2', read from the connection (empty text if unknown)."""
    info = getattr(engine.dialect, "server_version_info", None)
    return ".".join(str(n) for n in info) if info else ""


def connect(host, port, user, password, database):
    """Try to connect. Returns (engine, None) on success, or (None, plain-English message).

    An 'engine' is SQLAlchemy's reusable connection pool; the save step uses it to talk to MySQL."""
    problem = validate_form(host, port, user, password, database)
    if problem:
        return None, problem
    # imported here so the app still starts (in demo mode) even if SQLAlchemy had a problem
    from sqlalchemy import create_engine
    from sqlalchemy.engine import URL
    from sqlalchemy.exc import SQLAlchemyError

    # URL.create escapes special characters in the password safely
    url = URL.create("mysql+pymysql", username=user, password=password,
                     host=host, port=int(port), database=database)
    engine = create_engine(url, connect_args={"connect_timeout": 5}, pool_pre_ping=True)
    try:
        with engine.connect():  # opening a connection proves the login really works
            pass
        return engine, None
    except SQLAlchemyError as e:
        return None, friendly_db_error(e)
    except Exception:
        return None, "The database connection failed for an unexpected reason."
