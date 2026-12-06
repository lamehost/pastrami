# MIT License
#
# Copyright (c) 2026, Marco Marzetti <marco@lamehost.it>
#
# Permission is hereby granted, free of charge, to any person obtaining a copy
# of this software and associated documentation files (the "Software"), to deal
# in the Software without restriction, including without limitation the rights
# to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
# copies of the Software, and to permit persons to whom the Software is
# furnished to do so, subject to the following conditions:
#
# The above copyright notice and this permission notice shall be included in
# all copies or substantial portions of the Software.
#
# THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
# IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
# FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
# AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
# LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
# OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
# SOFTWARE.

"""
Implements the web frontend
"""

import json
import os
from datetime import datetime, timedelta, timezone
from typing import Annotated, Optional, no_type_check
from uuid import uuid4

import markdown
from fastapi import (
    APIRouter,
    Body,
    Depends,
    HTTPException,
    Path,
    Query,
    Request,
    Response,
)
from fastapi.responses import HTMLResponse, PlainTextResponse
from fastapi.templating import Jinja2Templates
from lxml import etree  # type: ignore
from pydantic import StringConstraints

from pastrami.database import Database, DuplicatedItemException, Text
from pastrami.settings import Settings
from pastrami.webapp.schema import TextSchema


class PrettyJSONResponse(Response):
    """
    Response class to return prettified JSON objects
    """

    media_type = "application/json"

    def render(self, content: str) -> bytes:
        """
        Renders content as prettified JSON.

        Arguments:
        ----------
        content: str
            The content to prettify

        Returns:
        --------
        bytes: The prettified JSON encoded as UTF-8
        """
        try:
            data = json.loads(content)
        except json.decoder.JSONDecodeError as error:
            raise HTTPException(
                status_code=406, detail=[{"msg": "This content is not JSON serializable"}]
            ) from error

        return json.dumps(data, indent=2).encode("utf-8")


class PrettyXMLResponse(Response):
    """
    Response class to return prettified XML objects
    """

    media_type = "text/xml"

    @no_type_check
    def render(self, content: str) -> bytes:
        # pylint: disable=c-extension-no-member
        """
        Renders content as prettified XML.

        Arguments:
        ----------
        content: str
            The content to prettify

        Returns:
        --------
        bytes: The prettified XML encoded as UTF-8
        """
        try:
            parser = etree.XMLParser(remove_blank_text=True)
            data = etree.XML(content, parser)
        except etree.XMLSyntaxError as error:
            raise HTTPException(
                status_code=406, detail=[{"msg": "This content is not XML serializable"}]
            ) from error

        etree.indent(data, space="    ")
        return etree.tostring(data)


def create_frontend(settings: Settings) -> APIRouter:
    """
    APIRouter factory.

    Generates frontend methods that will be included into webapp.

    Parameters:
    ----------
    settings: Settings
        App configuration settings
        If file doesn't exists, get from ENV.
        Default: False

    Returns:
    --------
    APIRouter: APIRouter instance
    """

    app_directory = os.path.dirname(os.path.realpath(__file__))
    templates = Jinja2Templates(directory=os.path.join(app_directory, "templates"))

    frontend = APIRouter()

    def get_database() -> Database:
        """
        Returns a database object instance initialized with the data from settings.database

        Returns:
        --------
        Database: The database object instance
        """
        return Database(**settings.database.model_dump())

    # Default web page
    @frontend.put(
        "/{text_id}",
        response_model=None,
        responses={
            200: {"description": "Success"},
            400: {"description": "Bad request"},
            413: {"description": "Content too large"},
            422: {"description": "Unprocessable entity"},
            503: {"description": "Transient error"},
        },
        tags=["Frontend"],
    )
    # pylint: disable=too-many-arguments, too-many-positional-arguments
    async def add_text(  # type: ignore
        response: Response,
        database: Annotated[Database, Depends(get_database())],
        text_id: Annotated[str, Path(description="Task identifier", examples=[str(uuid4())])],
        body: Annotated[
            str,
            StringConstraints(strip_whitespace=True, min_length=1),
            Body(..., description="Text content", media_type="text/plain"),
        ],
        created: Annotated[
            Optional[datetime],
            Query(
                description="Moment the text was created",
                default_factory=lambda: datetime.now(timezone.utc),
            ),
        ],
        expires: Annotated[
            Optional[datetime],
            Query(
                description="Moment the text will expire",
                default_factory=lambda: datetime.now(timezone.utc)
                + timedelta(seconds=settings.expires),
            ),
        ],
        ephemeral: Annotated[
            bool,
            Query(
                description="Whether the text should be deleted after first read",
            ),
        ] = False,
    ) -> TextSchema:
        """
        **Add text.**

        Stores text within the database. The `text_id` field and the `body` are mandatory.
        """
        if len(body) >= settings.maxlength:
            raise HTTPException(
                status_code=413,
                detail=[{"msg": f"Text is longer than {settings.maxlength} chars."}],
            )
        for char in ["."]:
            if char in text_id:
                raise HTTPException(
                    status_code=400, detail=[{"msg": f"Invalid character in text_id: {char}"}]
                )

        if created:
            # Override timezone to UTC
            created.replace(tzinfo=timezone.utc)
        else:
            created = datetime.now(timezone.utc)

        if expires:
            # Override timezone
            expires.replace(tzinfo=timezone.utc)
        else:
            expires = datetime.now(timezone.utc) + timedelta(seconds=settings.expires)

        # Add Text
        try:
            text = TextSchema.model_validate(
                await database.add_text(
                    Text(
                        text_id=text_id,
                        content=body,
                        created=created,
                        expires=expires,
                        ephemeral=ephemeral,
                    )
                )
            )
        except DuplicatedItemException as error:
            raise HTTPException(
                status_code=409, detail=[{"msg": f"Duplicated text ID: {text_id}"}]
            ) from error

        # Add META
        response.headers["expires"] = expires.strftime("%a, %d %b %Y %H:%M:%S GMT")  # NOSONAR

        return text

    @frontend.get(
        "/{text_id}",
        tags=["Frontend"],
        response_model=None,
        responses={
            200: {"description": "Success"},
            404: {"description": "Not found"},
        },
    )
    async def show_text_in_web_page(  # pyright: ignore[reportUnusedFunction]
        request: Request,
        database: Annotated[Database, Depends(get_database())],
        text_id: Annotated[str, Path(description="Task identifier", examples=[str(uuid4())])],
    ) -> PlainTextResponse | HTMLResponse | PrettyJSONResponse | PrettyXMLResponse | None:
        """
        **Show text in web page.**

        Retrieves the Text object associated with `text_id`. By default Text content is formated
        as HTML page and colorized with Google Code Prettify stylesheet. Other formatting options
        can be returned by attaching an extension at the end of `text_id`:
         - **No extension**: Google Code Prettify (default)
         - **.md**: Interpreted as Markdown and rendered as HTML
         - **.json**: Prettified JSON object
         - **.txt**: Text file
         - **.xml**: Prettified XML object
        """
        # Ignore common requests
        if text_id in ["favicon.ico", "index.html", "index.php"]:
            raise HTTPException(
                status_code=404, detail=[{"msg": f"Unable to find text: {text_id}"}]
            )

        # Find extension
        try:
            text_id, extension = text_id.lower().rsplit(".", 1)
        except ValueError:
            extension = ""

        # Get text from database
        try:
            text = await database.get_text(text_id)
        except ValueError as error:
            raise HTTPException(
                status_code=404, detail=[{"msg": f"Unable to find text: {text_id}"}]
            ) from error

        # Add META
        headers = {"expires": text["expires"].strftime("%a, %d %b %Y %H:%M:%S GMT")}  # NOSONAR

        match extension:
            case "json":
                # Render as plain JSON
                return PrettyJSONResponse(content=text["content"], headers=headers)
            case "md":
                # Render as markdown
                text["content"] = markdown.markdown(
                    str(text["content"]), extensions=["extra", "codehilite", "sane_lists", "toc"]
                )
                return templates.TemplateResponse(
                    request,
                    "markdown.jinja2",
                    {"request": request, "text": text},
                    headers=headers,
                )
            case "txt":
                # Render as plain text
                return PlainTextResponse(content=text["content"], headers=headers)
            case "xml":
                # Render as plain XML
                return PrettyXMLResponse(content=text["content"], headers=headers)
            case _:
                # Render ash HTML (default)
                return templates.TemplateResponse(
                    request,
                    "viewer.jinja2",
                    {
                        "request": request,
                        "maxlength": settings.maxlength,
                        "text": text,
                        "nonce": request.state.nonce,
                    },
                    headers=headers,
                )

    @frontend.get("/", tags=["Frontend"], response_model=None)
    async def show_web_page(  # pyright: ignore[reportUnusedFunction]
        request: Request,
    ) -> HTMLResponse:
        """
        **Show default web page.**
        """

        maxexpires = datetime.now(timezone.utc) + timedelta(seconds=settings.expires)

        return templates.TemplateResponse(
            request,
            "editor.jinja2",
            {
                "request": request,
                "maxlength": settings.maxlength,
                "text": False,
                "maxexpires": maxexpires,
                "nonce": request.state.nonce,
            },
        )

    return frontend
