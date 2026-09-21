class ApplicationError(Exception):
    """A safe application error suitable for returning through the API."""

    code = "application_error"
    status_code = 500
    default_message = "The application could not complete the request."

    def __init__(self, message: str | None = None) -> None:
        super().__init__(message or self.default_message)


class InvalidPDFError(ApplicationError):
    code = "invalid_pdf"
    status_code = 400
    default_message = "The uploaded file is not a valid PDF."


class PDFTooLargeError(ApplicationError):
    code = "pdf_too_large"
    status_code = 413
    default_message = "The uploaded PDF exceeds the configured size limit."


class PDFEncryptedError(ApplicationError):
    code = "pdf_encrypted"
    status_code = 422
    default_message = "Password-protected PDFs are not supported."


class DocumentNotFoundError(ApplicationError):
    code = "document_not_found"
    status_code = 404
    default_message = "The requested document was not found."


class DocumentStorageError(ApplicationError):
    code = "document_storage_error"
    status_code = 500
    default_message = "The document could not be stored."


class ChunkNotFoundError(ApplicationError):
    code = "chunk_not_found"
    status_code = 404
    default_message = "The requested document chunk was not found."


class DocumentHasNoChunksError(ApplicationError):
    code = "document_has_no_chunks"
    status_code = 422
    default_message = "This document has no text chunks to index."


class VectorIndexNotReadyError(ApplicationError):
    code = "vector_index_not_ready"
    status_code = 409
    default_message = "The vector index is not ready for this document."


class VectorIndexError(ApplicationError):
    code = "vector_index_error"
    status_code = 500
    default_message = "The vector index operation failed."


class RAGResponseError(ApplicationError):
    code = "rag_response_error"
    status_code = 502
    default_message = "The language model returned an invalid grounded answer."


class SelectionSourceMismatchError(ApplicationError):
    code = "selection_source_mismatch"
    status_code = 422
    default_message = (
        "The selected text could not be verified on the requested PDF page."
    )


class SelectionActionResponseError(ApplicationError):
    code = "selection_action_response_error"
    status_code = 502
    default_message = "The language model returned an empty selection result."
