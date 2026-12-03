from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .connection import Connection


class PreparedStatement:
    """
    A prepared statement is a parameterized query which can avoid planning the
    same query for repeated execution.
    """

    def __init__(
        self,
        connection: Connection,
        query: str,
        parameters: dict[str, Any] | None = None,
    ):
        """
        Parameters
        ----------
        connection : Connection
            Connection to a database.
        query : str
            Query to prepare.
        parameters : dict[str, Any]
            Parameters for the query.
        """
        if parameters is None:
            parameters = {}
        self._prepared_statement = connection._connection.prepare(query, parameters)
        self._connection = connection
        # Closed with the connection, and so before its database is destroyed.
        connection._register_prepared_statement(self)

    def close(self) -> None:
        """
        Release the underlying C-API prepared statement resources.

        The C-API ``PreparedStatement`` (from ``_riag_capi.py``) holds a
        ``riag_prepared_statement`` C struct that must be destroyed explicitly;
        it is NOT garbage-collected when the Python wrapper is dropped.
        The pybind variant is managed by ``shared_ptr`` and can be dropped
        without an explicit call.

        ``Connection.close()``, and with it ``Database.close()``, calls this
        method on every prepared statement of the connection so that resources
        are freed before the database is destroyed.
        """
        # __init__ may have raised before the attribute was set (e.g. an
        # unsupported parameter type); __del__ still calls close() then.
        prepared_statement = getattr(self, "_prepared_statement", None)
        if prepared_statement is None:
            return
        self._prepared_statement = None
        connection = getattr(self, "_connection", None)
        if connection is not None and connection.database._native_closed:
            # The database destroyed its native objects already, this one with them.
            return
        close_fn = getattr(prepared_statement, "close", None)
        if callable(close_fn):
            close_fn()

    def __del__(self) -> None:
        self.close()

    def is_success(self) -> bool:
        """
        Check if the prepared statement is successfully prepared.

        Returns
        -------
        bool
            True if the prepared statement is successfully prepared.
        """
        return self._native().is_success()

    def get_error_message(self) -> str:
        """
        Get the error message if the query is not prepared successfully.

        Returns
        -------
        str
            Error message.
        """
        return self._native().get_error_message()

    def _native(self) -> Any:
        """Return the backend prepared statement, or raise if it is closed."""
        if self._prepared_statement is None:
            msg = (
                "Database is closed"
                if self._connection.database.is_closed
                else "Prepared statement is closed"
            )
            raise RuntimeError(msg)
        return self._prepared_statement
