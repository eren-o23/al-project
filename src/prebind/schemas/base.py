from pydantic import BaseModel, ConfigDict


class Strict(BaseModel):
    """Base for every schema: immutable, and unknown fields are errors.

    Instances are re-validated when nested, so a subclass with extra fields cannot be passed
    off as its parent (a `Document` with text as a text-free `DocumentInfo`, for example).
    """

    model_config = ConfigDict(extra="forbid", frozen=True, revalidate_instances="always")
