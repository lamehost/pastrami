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
Object schemas used within the API
"""

from datetime import datetime, timezone
from typing import Annotated, Optional
from urllib.parse import quote_plus
from uuid import uuid4

from pydantic import AfterValidator, BaseModel, Field, StringConstraints


def validate_text_id(text_id: str) -> str:
    """
    Validates the text_id field to ensure it is a valid UUID4 string.
    """
    try:
        if text_id != quote_plus(text_id):
            raise ValueError("Text ID must be URL-safe")
        return text_id
    except ValueError as error:
        raise ValueError("Text ID must be URL-safe") from error


class TextSchema(BaseModel):
    """
    Defines the model to describe a Text
    """

    text_id: Annotated[
        str,
        StringConstraints(strip_whitespace=True, min_length=1, max_length=36),
        AfterValidator(validate_text_id),
    ] = Field(
        description="Task identifier",
        default_factory=lambda: str(uuid4()),
        examples=[str(uuid4())],
    )
    content: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)] = Field(
        description="Text content",
    )
    created: Optional[datetime] = Field(
        description="Moment the text was created",
        default_factory=lambda: datetime.now(timezone.utc),
    )
    expires: Optional[datetime] = Field(
        description="Moment the text will expire",
        default=None,
    )
    ephemeral: bool = Field(
        description="Whether the text should be deleted after first read",
        default=False,
    )
