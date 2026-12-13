"""
database connection and data manipulation base class API
========================================================
"""
from abc import ABC, abstractmethod
from collections.abc import Sequence
from typing import Any
import urllib.parse

from ae.app_log import ErrorMsgMixin                                # type: ignore
from ae.dynamicod import try_eval                                   # type: ignore
from ae.lockname import NamedLocks                                  # type: ignore


__version__ = '0.4.17'


NAMED_BIND_VAR_PREFIX: str = ':'        #: character to mark a bind variable in a sql query
CHK_BIND_VAR_PREFIX: str = 'CV_'
""" bind variable name prefix, to allow for same column/-name a new/separate value in e.g. the SET clause and
an old value in the WHERE clause. gets added to bind variables in filters/chk_values and extra where clauses. """


def connect_args_from_params(conn_params: dict[str, Any]) -> tuple[dict[str, str], list[str]]:
    """ split dict with database connection parameters into credentials and features.

    :param conn_params:         connection params dict.
    :return:                    tuple of credentials dict and features list.
    """
    credentials = {}
    features = []
    for arg_name, arg_val in conn_params.items():
        if isinstance(arg_val, str):
            credentials[arg_name] = arg_val
        elif not isinstance(arg_val, bool):
            features.append(f"{arg_name}={arg_val!r}")
        elif arg_val:
            features.append(arg_name)
    return credentials, features


def convert_bind_vars_to_named(sql: str, bind_vars: dict[str, Any]) -> str:
    """ replace the parameter style of bind variables from `pyformat` into `named`.

    :param sql:             query to scan for named bind variables.
    :param bind_vars:       dict of all available bind variables.
    :return:                adapted query string.
    """
    for key in bind_vars.keys():
        sql = sql.replace(NAMED_BIND_VAR_PREFIX + key, '%(' + key + ')s')
    return sql


def normalize_col_values(col_values: dict[str, Any]) -> dict[str, Any]:
    """ convert empty strings into real `None` values.

    :param col_values:          dict of column values (dict key is the column name).
    :return:                    col_values dict where empty values got replaced with `None` (also in original dict).
    """
    for key, val in col_values.items():
        if val == "":
            col_values[key] = None
    return col_values


def prepare_in_clause(sql: str, bind_vars: dict[str, Any] | None = None) -> tuple[str, dict[str, Any]]:
    """ replace list bind variables used in an IN clause with separate bind variables for each list item.

    :param sql:                 query to be executed.
    :param bind_vars:           dict of all available bind variables for the execution.
    :return:                    tuple of adapted query string and joined bind variables.
    """
    new_bind_vars = {}
    if bind_vars:
        for key, val in bind_vars.items():
            if isinstance(val, list):  # expand IN clause bind list variable to separate bind variables
                var_list = [key + '_' + str(_) for _ in range(len(val))]
                in_vars = ','.join([NAMED_BIND_VAR_PREFIX + c for c in var_list])
                sql = sql.replace(NAMED_BIND_VAR_PREFIX + key, in_vars)
                for var_val in zip(var_list, val):
                    new_bind_vars[var_val[0]] = var_val[1]
            else:
                new_bind_vars[key] = val
    return sql, new_bind_vars


def rebind(chk_values: dict[str, Any] | None = None,
           where_group_order: str = "",
           bind_vars: dict[str, Any] | None = None,
           extra_bind: dict[str, Any] | None = None
           ) -> tuple[dict[str, Any] | None, str, dict[str, Any]]:
    """ merge where_group_order string with chk_values filter dict and merge/rename bind variables.

    :param chk_values:          dict with column_name: value items, used to filter/restrict the resulting rows.
                                this method compiles this dict into a SQL WHERE clause expression. if
                                you also passed additional SQL clauses into the
                                :paramref:`~_rebind.where_group_order` then it will be merged with the
                                compiled expression. the names of the SQL parameters and related bind variables
                                are build from the column names/keys of this dict, and will be prefixed with
                                :data:`CHK_BIND_VAR_PREFIX`.
                                specifying `None` or an empty dict to this and to the :paramref:`~_rebind.extra_bind`
                                arguments will disable any filtering. if only this argument is `None`/empty
                                then the first item of the :paramref:`~_rebind.extra_bind` dict will
                                be used as filter.
    :param where_group_order:   SQL part with optional WHERE/GROUP/ORDER clauses (the part after the WHERE),
                                including bind variables in the :ref:`named parameter style <sql-parameter-style>`.
    :param bind_vars:           dict with bind variables (variable name has to be prefixed
                                in :paramref:`~_rebind.where_group_order` with :data:`CHK_BIND_VAR_PREFIX`).
    :param extra_bind:          additional dict with bind variables (variable name has NOT to be prefixed/adapted
                                in :paramref:`~_rebind.where_group_order` argument).
    :return:                    tuple of corrected/rebound values of chk_values, where_group_order and bind_vars.
    """
    rebound_vars: dict[str, Any] = {}   # use new instance to not change callers bind_vars dict

    if extra_bind:
        rebound_vars.update(extra_bind)
        if not chk_values:      # in (None, {}):
            chk_values = dict([next(iter(extra_bind.items()))])     # use first dict item as pkey check value

    if chk_values:
        rebound_vars.update({CHK_BIND_VAR_PREFIX + k: v for k, v in chk_values.items()})
        extra_where = " AND ".join([f"{k} = {NAMED_BIND_VAR_PREFIX}{CHK_BIND_VAR_PREFIX}{k}"
                                    for k in chk_values.keys()])
        if not where_group_order:
            where_group_order = extra_where
        elif where_group_order.upper().startswith(('GROUP BY', 'ORDER BY')):
            where_group_order = f"{extra_where} {where_group_order}"
        else:
            where_group_order = f"({extra_where}) AND {where_group_order}"

    if not where_group_order:
        where_group_order = '1=1'

    if bind_vars:
        rebound_vars.update({CHK_BIND_VAR_PREFIX + k: v for k, v in bind_vars.items()})

    return chk_values, where_group_order, rebound_vars


def thread_lock_init(table_name: str, chk_values: dict[str, Any]) -> NamedLocks:
    """ created named locking instance for passed table and filter/check expression.

    :return:    :class:`~.lockname.NamedLocks` instance for this table and filter.
    """
    return NamedLocks(table_name + str(sorted(chk_values.items())))


class DbBase(ErrorMsgMixin, ABC):
    """ abstract database connector base class for the `ae` namespace database layers. """
    param_style = 'named'

    def __init__(self, credentials: dict[str, str], features: Sequence[str] = ()):
        """ create instance of generic database object (base class for real database like e.g. Postgres or oracle).

        :param credentials:     dict with database driver specific account credentials,
                                containing e.g. username, password, token, dsn...
        :param features:        optional list with special connection feature parameters for the database.
                                they will also be passed as connection parameters to the database driver. the main
                                differences to credentials are that a feature without any value will be interpreted
                                as boolean `True` and that features can have any value that can be specified as a
                                literal (like int or even datetime).
        """
        super().__init__()                  # init ErrorMsgMixin.po/.dpo/.vpo

        self.credentials = credentials      #: credentials to connect database
        self.features = features            #: extra database driver connection parameters

        self.conn: Any | None = None        #: database driver connection
        self.curs: Any | None = None        #: database driver cursor

    def __repr__(self) -> str:
        """ representation string of this :class:`DbBase` instance.

        :return:                representation string of this instance.
        """
        return (f"{self.__class__.__name__}({self.credentials=}, {self.features=}): "
                f"{self.conn=} {self.curs=} {self.param_style=} {self.error_message=}")

    @abstractmethod
    def connect(self) -> str:
        """ subclass has to implement this method, which is initializing the db-specific :attr:`.conn` attribute. """

    def call_proc(self, proc_name: str, proc_args: Sequence, ret_dict: dict[str, Any] | None = None) -> str:
        """ execute stored procedure on database server.

        :param proc_name:       name of the stored procedure.
        :param proc_args:       tuple of parameters/arguments passed to the stored procedure.
        :param ret_dict:        optional dict - if passed then the dict item with the key `return` will be
                                set/updated to the value returned from the stored procedure/database.
        :return:                empty string if no error occurred else the error message.
        """
        self.error_message = ""
        try:
            assert self.curs is not None, "cursor is not initialized"
            ret = self.curs.callproc(proc_name, proc_args)
            if ret_dict is not None:
                ret_dict['return'] = ret
        except Exception as exc:            # pylint: disable=broad-exception-caught
            self.error_message = f"call_proc() {exc=} for {self}"
        return self.error_message

    def close(self, commit: bool = True) -> str:
        """ close the connection to the database driver and server.

        :param commit:          pass `False` to prevent commit (and also execute rollback) before closure of connection.
        :return:                empty string if no error occurred else the error message.
        """
        self.error_message = ""
        if self.conn:
            if commit:
                self.error_message = self.commit()
            else:
                self.error_message = self.rollback()
            try:
                if self.curs:
                    self.curs.close()
                    self.curs = None
                    self.dpo(f"close(): cursor closed for {self}")
                self.conn.close()
                self.conn = None
                self.dpo(f"close(): connection closed for {self}")
            except Exception as exc:        # pylint: disable=broad-exception-caught
                self.error_message = f"close() {exc=} for {self}"
                self.po(self.error_message)
        return self.error_message

    def commit(self, reset_error_message: bool = False) -> str:
        """ commit the current transaction if the database driver supports/implements a commit method.

        :param reset_error_message: specify `True` to reset the last error message of this instance before the commit.
        :return:                    last error message or empty string if no error happened.
        """
        if reset_error_message:
            self.error_message = ""

        if self.conn and getattr(self.conn, 'commit', None):
            try:
                assert self.conn is not None, "connection is not initialized"
                self.conn.commit()
                self.dpo(f"commit() on {self}")
            except Exception as exc:        # pylint: disable=broad-exception-caught
                self.error_message = f"commit() {exc=} for {self}"
                self.po(self.error_message)

        return self.error_message

    def connect_params(self) -> dict[str, Any]:
        """ merges self.credentials with self.features into a database driver connection parameters dict.

        :return:                new dict with the items from self.credentials and then extended with
                                the entries of self.features.

                                credential values are always of type str, only features can be of any type.
                                features without a specified value are set `True`. all keys of the returned dict
                                will be in lower-case.
        """
        conn_dict: dict[str, Any] = {k.lower(): v for k, v in self.credentials.items()}
        for feat in [_ for _ in self.features if _]:
            key_val = feat.split('=', maxsplit=1)
            conn_dict[key_val[0].lower()] = try_eval(key_val[1]) if len(key_val) > 1 else True

        if 'url' in conn_dict:
            url_parts = urllib.parse.urlparse(conn_dict.pop('url'))
            if 'user' not in conn_dict and (_username := url_parts.username):
                conn_dict['user'] = _username
            if 'password' not in conn_dict and (_password := url_parts.password):
                conn_dict['password'] = _password
            if 'host' not in conn_dict and (_hostname := url_parts.hostname):
                conn_dict['host'] = _hostname
            if 'port' not in conn_dict and (_port := url_parts.port):
                conn_dict['port'] = _port
            if 'dbname' not in conn_dict and (_path := url_parts.path):
                conn_dict['dbname'] = _path[1:]         # remove leading slash character (path root)

        return conn_dict

    def create_cursor(self):
        """ allow subclass to create Python DB API-conform database driver cursor """
        try:
            assert self.conn, "connection is not initialized"
            self.curs = self.conn.cursor()
            self.dpo(f"create_cursor(): database cursor created for {self}")
        except Exception as exc:            # pylint: disable=broad-exception-caught
            self.error_message = f"create_cursor() {exc=} for {self}"
            self.po(self.error_message)

    def cursor_description(self) -> str | None:
        """ return description text if opened cursor or `None` if cursor is closed or not yet opened. """
        if self.curs is not None:
            return self.curs.description
        return None

    def delete(self, table_name: str, chk_values: dict[str, Any] | None = None, where_group_order: str = '',
               bind_vars: dict[str, Any] | None = None, commit: bool = False) -> str:
        """ execute a DELETE command against a table.

        :param table_name:          name of the database table.
        :param chk_values:          dict of column names/values to identify the record(s) to delete.
        :param where_group_order:   extra SQL added after the WHERE clause (merged with chk_values by :meth:`.rebind`).
                                    this string can include additional WHERE expressions with extra bind variables.
        :param bind_vars:           dict of extra bind variables (key=variable name, value=value).
        :param commit:              bool value to specify if commit should be done. specify `True` to commit.
        :return:                    last error message or empty string if no errors occurred.
        """
        chk_values, where_group_order, bind_vars = rebind(chk_values, where_group_order, bind_vars)
        sql = f"DELETE FROM {table_name} WHERE {where_group_order}"

        if not chk_values:      # not in ({}, None)
            self.error_message = f"delete(): chk_values cannot be None for {self}"
        else:
            with thread_lock_init(table_name, chk_values):
                self.execute_sql(sql, commit=commit, bind_vars=bind_vars)

        return self.error_message

    def execute_sql(self, sql: str, commit: bool = False, bind_vars: dict[str, Any] | None = None) -> str:
        """ execute SQL query with optional bind variables.

        :param sql:         SQL query to execute.
        :param commit:      pass `True` to execute a COMMIT command directly after the query execution.
        :param bind_vars:   optional dict with bind variables.
        :return:            empty string if no error occurred else the error message.
        """
        action = sql.split()[0]
        if action.startswith(('--', '/*')):
            action = 'SCRIPT'
        elif action.upper().startswith('CREATE'):
            action += ' ' + sql.split()[1]

        if self.conn or not self.connect():     # lazy connection
            self.error_message = ""
            sql, bind_vars = prepare_in_clause(sql, bind_vars)
            if self.param_style == 'pyformat':
                sql = convert_bind_vars_to_named(sql, bind_vars)
            try:
                assert self.curs is not None, "cursor is not initialized"
                if bind_vars:
                    self.curs.execute(sql, bind_vars)
                else:
                    # if no bind vars then call without to prevent error "'dict' object does not support indexing"
                    # .. in scripts with the % char (like e.g. dba_create_audit.sql)
                    self.curs.execute(sql)

                assert self.conn is not None, "connection is not initialized"
                if commit:
                    self.conn.commit()
                self.dpo(f"execute_sql({sql}, {bind_vars}) {action} rows={self.curs.rowcount}"
                         f" desc:{self.curs.description} for {self}")

            except Exception as exc:        # pylint: disable=broad-exception-caught
                self.error_message = f"execute_sql() {action} {exc=} {sql=} {bind_vars=} for {self}"
                self.po(self.error_message)

        return self.error_message

    def fetch_all(self) -> Sequence[tuple]:
        """ fetch all the rows found from the last executed SELECT query.

        :return:                empty list on error or if query result is empty, else a list of database rows.
        """
        self.error_message = ""
        rows: Sequence = []
        try:
            assert self.curs is not None, "cursor is not initialized"
            rows = self.curs.fetchall()
            self.dpo(f"fetch_all(), 1st of {len(rows)} recs: {rows[:1]} for {self}")
        except Exception as exc:            # pylint: disable=broad-exception-caught
            self.error_message = f"fetch_all() {exc=} for {self}"
            self.po(self.error_message)
        return rows

    def fetch_value(self, col_idx: int = 0) -> Any:
        """ fetch the value of a column of the first/next row of the found rows of the last SELECT query.

        :param col_idx:     index of the column with the value to fetch and return.
        :return:            value of the column at index :paramref:`~.fetch_value.col_idx`.
        """
        self.error_message = ""
        val = None
        try:
            assert self.curs is not None, "cursor is not initialized"
            values = self.curs.fetchone()
            if values:
                val = values[col_idx]
            self.dpo(f"fetch_value() retrieved values: {values}[{col_idx}]={val!r} for {self}")
        except Exception as exc:            # pylint: disable=broad-exception-caught
            self.error_message = f"fetch_value()[{col_idx}] {exc=} {getattr(self.curs, 'statusmessage', "")} for {self}"
            self.po(self.error_message)
        return val

    def get_row_count(self) -> int:
        """ determine rowcount of last executed query.

        :return:    the number of affected rows of the last query or -1 if cursor is not initialized.
        """
        if self.curs is None:
            self.error_message = f"get_row_count(): cursor is not initialized for {self}"
            return -1
        return self.curs.rowcount

    def insert(self, table_name: str, col_values: dict[str, Any], returning_column: str = '',
               commit: bool = False) -> str:
        """ execute an INSERT command to add one record to a database table.

        :param table_name:          name of the database table.
        :param col_values:          dict of inserted column values with the column name as key.
        :param returning_column:    name of column which value will be returned by next fetch_all/fetch_value() call.
        :param commit:              bool value to specify if commit should be done. Pass `True` to commit.
        :return:                    last error message or empty string if no errors occurred.
        """
        normalize_col_values(col_values)
        sql = f"INSERT INTO {table_name} (" + ", ".join(col_values.keys()) \
              + ") VALUES (" + ", ".join([NAMED_BIND_VAR_PREFIX + c for c in col_values.keys()]) + ")"
        if returning_column:
            sql += " RETURNING " + returning_column
        return self.execute_sql(sql, commit=commit, bind_vars=col_values)

    def rollback(self, reset_error_message: bool = False) -> str:
        """ roll the current transaction back if the DB driver supports transactions and does have a rollback method.

        :param reset_error_message: specify `True` to reset the last error message of this instance before the rollback.
        :return:                    last error message or empty string if no error happened.
        """
        if reset_error_message:
            self.error_message = ""

        if self.conn and getattr(self.conn, 'rollback', None):
            try:
                assert self.conn is not None, "connection is not initialized"
                self.conn.rollback()
                self.dpo(f"rollback() on {self}")
            except Exception as exc:        # pylint: disable=broad-exception-caught
                self.error_message = f"rollback() {exc=} for {self}"
                self.po(self.error_message)

        return self.error_message

    # pylint: disable=too-many-arguments,too-many-positional-arguments
    def select(self, from_join: str = "", cols: Sequence[str] = (), chk_values: dict[str, Any] | None = None,
               where_group_order: str = '', bind_vars: dict[str, Any] | None = None, hints: str = '') -> str:
        """ execute a SELECT query against a database table.

        :param from_join:           name(s) of the involved database table(s), optional with JOIN clause(s).
                                    passing an empty string results in a SELECT statement without the FROM keyword.
        :param cols:                sequence of the column names that will be selected and included in the resulting
                                    data-rows.
        :param chk_values:          dict of column names/values to identify selected record(s).
        :param where_group_order:   extra SQL added after the WHERE clause (merged with chk_values by :meth:`.rebind`).
                                    this string can include additional WHERE expressions with extra bind variables,
                                    ORDER BY and GROUP BY expressions. these special/extra bind variables have to be
                                    specified in the :paramref:`~.upsert.bind_vars` argument and have to be
                                    prefixed with the string `'CV_'` in the WHERE clause (see also the
                                    :data:`CHK_BIND_VAR_PREFIX` data constant in this module).
        :param bind_vars:           dict of extra bind variables (key=variable name, value=value).
        :param hints:               optional SELECT optimization hint string.
        :return:                    last error message or empty string if no errors occurred.
                                    use the methods :meth:`.fetch_all` or :meth:`.fetch_value` to retrieve
                                    the resulting data-rows.
        """
        if not cols:
            cols = list('*')
        chk_values, where_group_order, bind_vars = rebind(chk_values, where_group_order, bind_vars)
        if from_join:
            from_join = " FROM " + from_join
        sql = f"SELECT {hints} {','.join(cols)}{from_join} WHERE {where_group_order}"
        return self.execute_sql(sql, bind_vars=bind_vars)

    def selected_column_names(self) -> list[str]:
        """ determine the column names fo the last executed SELECT query.

        :return:    list of column names - order by column index.
        """
        curs_desc = self.cursor_description()
        col_names = []
        if curs_desc:
            for col_desc in curs_desc:
                col_names.append(col_desc[0])
        return col_names

    # pylint: disable=too-many-arguments,too-many-positional-arguments
    def update(self, table_name: str, col_values: dict[str, Any], chk_values: dict[str, Any] | None = None,
               where_group_order: str = '', bind_vars: dict[str, Any] | None = None,
               commit: bool = False, locked_cols: Sequence[str] = ()) -> str:
        """ execute an UPDATE command against a database table.

        :param table_name:          name of the database table.
        :param col_values:          dict of inserted/updated column values with the column name as key.
        :param chk_values:          dict of column names/values to identify affected record(s).
                                    if not passed then the first name/value of :paramref:`~update.col_values` is
                                    used as primary key check/filter value.
        :param where_group_order:   extra SQL added after the WHERE clause (merged with chk_values by :meth:`.rebind`).
                                    this string can include additional WHERE expressions with extra bind variables,
                                    ORDER BY and GROUP BY expressions. these special/extra bind variables have to be
                                    specified in the :paramref:`~.upsert.bind_vars` argument and have to be
                                    prefixed with the string `'CV_'` (see also the :data:`CHK_BIND_VAR_PREFIX`
                                    data constant in this module).
        :param bind_vars:           dict of extra bind variables (key=variable name, value=value).
        :param commit:              bool value to specify if commit should be done. specify `True` to commit.
        :param locked_cols:         list of column names not be overwritten on update of column value is not empty.
        :return:                    last error message or empty string if no errors occurred.
        """
        normalize_col_values(col_values)
        chk_values, where_group_order, bind_vars = rebind(chk_values, where_group_order, bind_vars,
                                                          extra_bind=col_values)
        sql = "UPDATE " + table_name \
              + " SET " + ", ".join([
                  f"{col} = " + (f"COALESCE({col}, {NAMED_BIND_VAR_PREFIX}{col})" if col in locked_cols else
                                 f"{NAMED_BIND_VAR_PREFIX}{col}")
                  for col in col_values.keys()])
        if where_group_order:
            sql += " WHERE " + where_group_order

        if chk_values is None:
            self.error_message = f"update(): {col_values=} and {chk_values=} cannot be empty for {self}"
        else:
            with thread_lock_init(table_name, chk_values):
                self.execute_sql(sql, commit=commit, bind_vars=bind_vars)

        return self.error_message

    # pylint: disable=too-many-arguments,too-many-positional-arguments
    def upsert(self, table_name: str, col_values: dict[str, Any], chk_values: dict[str, Any],
               where_group_order: str = '', bind_vars: dict[str, Any] | None = None,
               returning_column: str = '', commit: bool = False, locked_cols: Sequence[str] = (),
               multiple_row_update: bool = True) -> str:
        """ execute an INSERT or UPDATE command against a record of a database table (UPDATE if record already exists).

        :param table_name:          name of the database table.
        :param col_values:          dict of inserted/updated column values with the column name as key.
        :param chk_values:          dict of column names/values to identify affected record(s), also used to
                                    check if record already exists (and data has to updated instead of inserted).
                                    if not specified then the first name/value of col_values is used as primary key
                                    check/filter value.
        :param where_group_order:   extra SQL added after the WHERE clause (merged with chk_values by :meth:`.rebind`).
                                    this string can include additional WHERE expressions with extra bind variables,
                                    ORDER BY and GROUP BY expressions. these special/extra bind variables have to be
                                    specified in the :paramref:`~.upsert.bind_vars` argument and have to be
                                    prefixed with the string `'CV_'` in the query string (see also the
                                    :data:`CHK_BIND_VAR_PREFIX` data constant in this module).
        :param bind_vars:           dict of extra bind variables (key=variable name, value=value).
        :param returning_column:    name of column which value will be returned by next fetch_all/fetch_value() call.
        :param commit:              bool to specify if commit should be done. specify `True` to commit record changes.
        :param locked_cols:         list of column names not be overwritten on update of column value is not empty.
        :param multiple_row_update: allow update of multiple records with the same chk_values.
        :return:                    last error message or empty string if no errors occurred.
        """
        normalize_col_values(col_values)

        with thread_lock_init(table_name, chk_values):
            if not self.select(table_name, ["count(*)"],
                               chk_values=chk_values, where_group_order=where_group_order, bind_vars=bind_vars):
                count = self.fetch_value()
                if not self.error_message:
                    if count == 1 or (multiple_row_update and count > 1):
                        if not self.update(table_name, col_values, chk_values=chk_values,
                                           where_group_order=where_group_order, bind_vars=bind_vars,
                                           commit=commit, locked_cols=locked_cols) \
                                and returning_column:
                            self.select(table_name, [returning_column],
                                        chk_values=chk_values, where_group_order=where_group_order, bind_vars=bind_vars)
                    elif count == 0:
                        col_values.update(chk_values)
                        self.insert(table_name, col_values, returning_column=returning_column, commit=commit)
                    else:               # count not in (0, 1) and multi_row_update ==
                        self.error_message = f"upsert(): SELECT COUNT(*) returned {count}; args={table_name}, " \
                                            f"{col_values}, {chk_values}, {where_group_order}, {bind_vars} for {self}"
        return self.error_message
