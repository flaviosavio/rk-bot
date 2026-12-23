from urllib.parse import urlencode

from bs4 import BeautifulSoup


def read_page(response):
    """
    Returns the body of a response as text.
    The page is read as UTF-8, falling back to Windows-1252 if it isn't valid UTF-8.
    Arguments:
    - `response`: The response returned by Character.visit()
    """
    data = response.read()
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode("windows-1252", "replace")


def encode_form(fields):
    """
    Returns the form fields encoded as the bytes that a POST request needs.
    Arguments:
    - `fields`: A dictionary with the names and values of the fields
    """
    return urlencode(fields).encode("ascii")


def parse_html(text):
    """
    Returns the BeautifulSoup object for a piece of HTML.
    Arguments:
    - `text`: The HTML to parse
    """
    return BeautifulSoup(text, "html.parser")
