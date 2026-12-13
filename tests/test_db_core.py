""" ae.db_core unit tests """
import pytest

from ae.lockname import NamedLocks


from ae.db_core import (
    CHK_BIND_VAR_PREFIX, NAMED_BIND_VAR_PREFIX,
    connect_args_from_params, convert_bind_vars_to_named, normalize_col_values, prepare_in_clause, rebind,
    thread_lock_init,
    DbBase)


PROC_NAME = 'PROC_NAME'
PROC_ARGS = ('PROC_ARG1', 'PROC_ARG2')
FETCH_ALL_VALUES = [(1, 'COL2_VAL', 'COL3_VAL')]    # the 1 value is used for test_upsert*()


class XxConn:
    """ Python DB API connection stub/spy """
    def connect(self, *args, **kwargs):
        """ Conn.connect """
        return self, args, kwargs

    def cursor(self):
        """ Conn.cursor """
        return XxCurs(self)

    def commit(self):
        """ Conn.commit """
        return

    def rollback(self):
        """ Conn.rollback """
        return

    def close(self):
        """ Conn.close """
        return


class XxCurs:
    """ Python DB API cursor stub/spy """
    description = (('COL1', ), ('COL2', ), )
    statusmessage = "XxCursStatusMessage"
    rowcount = 0

    def __init__(self, conn):
        self.conn_obj = conn
        self.exec_sql = ""
        self.exec_bind_vars = {}

    def callproc(self, proc_name, proc_args):
        """ Curs.callproc """
        return self, proc_name, proc_args

    def close(self):
        """ Curs.close """
        return

    def execute(self, sql, bind_vars=None):
        """ Curs.execute """
        self.exec_sql = sql
        self.exec_bind_vars = bind_vars

    def fetchall(self):
        """ Curs.fetchall """
        self.rowcount = 1
        return FETCH_ALL_VALUES or self

    def fetchone(self):
        """ Curs.fetchone """
        self.rowcount = 1
        return FETCH_ALL_VALUES[0] or self


class ZzDb(DbBase):
    """ simple inherit from DbBase ABC """
    def connect(self) -> str:
        """ simple stub """
        return self.error_message


class XxDb(DbBase):
    """ Python DB API database stub/spy """
    def connect(self):
        """ DB.connect """
        self.conn = XxConn()
        self.create_cursor()
        return self.error_message


DB_USER = 'db_user'
DB_PASSWORD = 'db_password'
DB_NAME = 'db_name'
CREDENTIALS = {'User': DB_USER, 'Password': DB_PASSWORD, 'Dbname': DB_NAME}
FEATURES = ["flag", "strVal='strVal'", "intVal=369"]
# for DB URL tests - dialect and driver cannot contain underscore character
DB_URL = "dialect+driver://url_db_user:url_db_password@url_db_host:12345/url_db_name"


@pytest.fixture
def credentials_features(cons_app):
    """ providing tst DB credentials and features """
    return CREDENTIALS, FEATURES


@pytest.fixture
def db(credentials_features):
    """ Python DB API base DB stub/spy """
    return ZzDb(*credentials_features)


@pytest.fixture
def xx(credentials_features):
    """ Python DB API connected DB stub/spy """
    ret = XxDb(*credentials_features)
    ret.connect()
    return ret


class TestHelpers:
    def test_connect_args_from_params_empty(self):
        params = {}
        credentials, features = connect_args_from_params(params)
        assert isinstance(credentials, dict)
        assert len(credentials) == 0
        assert isinstance(features, list)
        assert len(features) == 0

    def test_connect_args_from_params_feat_empty(self):
        params = {'user': 'user', 'password': 'password'}
        credentials, features = connect_args_from_params(params)
        assert len(credentials) == 2
        assert credentials['user'] == 'user'
        assert credentials['password'] == 'password'
        assert len(features) == 0

    def test_connect_args_from_params_types(self, db):
        params = {'intVal': 123, 'strVal': 'string', 'trueVal': True, 'falseVal': False, 'byteVal': b'bytes'}
        credentials, features = connect_args_from_params(params)
        assert len(credentials) == 1
        assert credentials['strVal'] == 'string'
        assert len(features) == 3
        assert 'intVal=123' in features
        assert 'trueVal' in features
        assert 'falseVal' not in features
        assert "byteVal=b'bytes'" in features

        chk_params = {k.lower(): v for k, v in params.items() if k != 'falseVal'}
        db.credentials = credentials
        db.features = features
        assert chk_params == db.connect_params()

    def test_convert_bind_vars_to_named(self):
        sql = "SELECT a FROM b WHERE c > :d"
        assert convert_bind_vars_to_named(sql, {'d': 1}) == "SELECT a FROM b WHERE c > %(d)s"

        sql = "SELECT a FROM b WHERE c > %(d)s"
        assert convert_bind_vars_to_named(sql, {'d': 1}) == sql     # if already in

    def test_normalize_col_values(self):
        assert normalize_col_values({'tst_col': ""}) == {'tst_col': None}
        assert normalize_col_values({'tst_col': None}) == {'tst_col': None}
        assert normalize_col_values({'tst_col': 0}) == {'tst_col': 0}
        assert normalize_col_values({'tst_col': 0.0}) == {'tst_col': 0.0}
        assert normalize_col_values({'tst_col': False}) == {'tst_col': False}

    def test_prepare_in_clause(self):
        sql = "SELECT a FROM b WHERE c IN (:d)"
        sqo, bind = prepare_in_clause(sql, {'d': 1})
        assert sqo == sql
        assert bind == {'d': 1}

        sqo, bind = prepare_in_clause(sql, {'d': [1, 2]})
        assert sqo == "SELECT a FROM b WHERE c IN (:d_0,:d_1)"
        assert bind == {'d_0': 1, 'd_1': 2}

    def test_rebind_ensure_nonempty_chk(self):
        chk_values = {}
        where_group_order = " GROUP BY x ORDER BY y"
        bind_vars = {'d': 2}
        extra_binds = {'e': 3}
        new_chk, new_where_group_order, new_bind_vars = rebind(chk_values, where_group_order, bind_vars, extra_binds)
        assert new_chk == extra_binds
        assert f"{NAMED_BIND_VAR_PREFIX}{CHK_BIND_VAR_PREFIX}e" in new_where_group_order
        assert new_bind_vars == {CHK_BIND_VAR_PREFIX + 'd': 2, CHK_BIND_VAR_PREFIX + 'e': 3, 'e': 3}

    def test_rebind_ensure_nonempty_where_group_order(self):
        chk = {'d': 1}
        where_group_order = ""
        bind_vars = {}
        new_chk, new_where_group_order, new_bind_vars = rebind(chk, where_group_order, bind_vars)
        assert new_chk is chk
        assert f"{NAMED_BIND_VAR_PREFIX}{CHK_BIND_VAR_PREFIX}d" in new_where_group_order
        assert new_bind_vars == {CHK_BIND_VAR_PREFIX + 'd': 1}

    def test_rebind_ensure_nonempty_where_group_order_without_chk(self):
        chk = {}
        where_group_order = ""
        bind_vars = {}
        new_chk, new_where_group_order, new_bind_vars = rebind(chk, where_group_order, bind_vars)
        assert new_chk is chk
        assert new_where_group_order != ""    # 1=1
        assert new_bind_vars == chk

    def test_rebind_chk_into_order_where_group_order(self):
        chk = {'d': 1}
        where_group_order = "order by x"
        bind_vars = {}
        new_chk, new_where_group_order, new_bind_vars = rebind(chk, where_group_order, bind_vars)
        bdn = f"{NAMED_BIND_VAR_PREFIX}{CHK_BIND_VAR_PREFIX}d"
        assert new_chk is chk
        assert bdn in new_where_group_order
        assert new_where_group_order.find(bdn) < new_where_group_order.find('order by')
        assert new_bind_vars == {CHK_BIND_VAR_PREFIX + 'd': 1}

    def test_rebind_chk_into_group_where_group_order(self):
        chk = {'d': 1}
        where_group_order = "group by x"
        bind_vars = {}
        new_chk, new_where_group_order, new_bind_vars = rebind(chk, where_group_order, bind_vars)
        bdn = f"{NAMED_BIND_VAR_PREFIX}{CHK_BIND_VAR_PREFIX}d"
        assert new_chk is chk
        assert bdn in new_where_group_order
        assert new_where_group_order.find(bdn) < new_where_group_order.find('group by')
        assert new_bind_vars == {CHK_BIND_VAR_PREFIX + 'd': 1}

    def test_rebind_merge_bind_vars(self):
        chk = {'d': 1}
        where_group_order = "c = 'city' GROUP BY x ORDER BY y"
        bind_vars = {'v': 2}
        extra_binds = {'e': 3}
        new_chk, new_where_group_order, new_bind_vars = rebind(chk, where_group_order, bind_vars, extra_binds)
        assert new_chk is chk
        assert f"{NAMED_BIND_VAR_PREFIX}{CHK_BIND_VAR_PREFIX}d" in new_where_group_order
        assert new_bind_vars == {'CV_d': 1, 'CV_v': 2, 'e': 3}

    def test_rebind_overwrite_bind_vars(self):
        chk = {'d': 1}
        where_group_order = "c = 'city' GROUP BY x ORDER BY y"
        bind_vars = {'d': 2}
        extra_binds = {'e': 3}
        new_chk, new_where_group_order, new_bind_vars = rebind(chk, where_group_order, bind_vars, extra_binds)
        assert chk is new_chk
        assert f"{NAMED_BIND_VAR_PREFIX}{CHK_BIND_VAR_PREFIX}d" in new_where_group_order
        assert new_bind_vars == {'CV_d': 2, 'e': 3}

    def test_thread_lock_init(self):
        lock = thread_lock_init('TABLE_NAME', {'chk': 99})
        assert isinstance(lock, NamedLocks)


class TestDbBaseUnconnected:
    def test_init(self, db):
        assert db.credentials == CREDENTIALS
        assert db.features == FEATURES
        assert db.credentials['User'] == DB_USER
        assert db.credentials['Password'] == DB_PASSWORD
        assert db.credentials['Dbname'] == DB_NAME
        assert db.conn is None
        assert db.curs is None
        assert db.error_message == ""
        assert db.param_style == 'named'

    def test_create_cursor_ex_cov(self, db):
        assert db.error_message == ""
        db.create_cursor()     # produces error because db.conn is not initialized
        assert db.error_message

    def test_call_proc_ex_cov(self, db):
        db.call_proc('', ())
        assert db.error_message

    def test_close_ex_cov(self, db):
        db.conn = "invalidConnObj"
        db.close()
        assert db.error_message

    def test_commit_ex_cov(self, db):
        class InvalidConnObj:
            """ invalid connection class """
            commit = 'invalid_commit_method'
        db.conn = InvalidConnObj()
        db.commit()
        assert db.error_message

    def test_connect(self, db):
        assert db.connect() == ""

    def test_connect_kwargs_is_copy(self, db):
        assert db.connect_params() is not CREDENTIALS

    def test_connect_kwargs_has_credentials(self, db):
        cka = db.connect_params()
        for key, val in db.credentials.items():
            key = key.lower()
            assert key in cka
            assert cka[key] == val

    def test_connect_kwargs_has_feats(self, db):
        cka = db.connect_params()
        for feat in db.features:
            if feat:
                key_val = feat.split('=', maxsplit=1)
                key = key_val[0].lower()
                assert key in cka
                val = cka[key]
                assert val == eval(key_val[1]) if len(key_val) > 1 else True

    def test_connect_url_user(self, db):
        db.credentials['url'] = DB_URL
        db.credentials.pop('User')
        cka = db.connect_params()
        assert cka['user'] == 'url_' + DB_USER

    def test_connect_url_password(self, db):
        db.credentials['url'] = DB_URL
        db.credentials.pop('Password')
        cka = db.connect_params()
        assert cka['password'] == 'url_' + DB_PASSWORD

    def test_connect_url_db_name(self, db):
        db.credentials['url'] = DB_URL
        db.credentials.pop('Dbname')
        cka = db.connect_params()
        assert cka['dbname'] == 'url_' + DB_NAME

    def test_cursor_description_no_curs_cov(self, db):
        assert db.cursor_description() is None

    def test_execute_sql_ex_cov(self, db):
        db.conn = XxConn()
        db.execute_sql('InvalidSQLOnUnconnectedConn')
        assert db.error_message

    def test_fetch_all_ex_cov(self, db):
        rows = db.fetch_all()
        assert isinstance(rows, list)
        assert db.error_message

    def test_rollback_ex_cov(self, db):
        class InvalidConnObj:
            """ invalid connection class """
            rollback = 'invalid_rollback_method'
        db.conn = InvalidConnObj()
        db.rollback()
        assert db.error_message


class TestBaseDbStubConnected:
    def test_call_proc(self, xx):
        ret = {}
        xx.call_proc(PROC_NAME, PROC_ARGS, ret_dict=ret)
        assert xx.error_message == ""
        cur, prn, pra = ret['return']
        assert isinstance(cur, XxCurs)
        assert prn == PROC_NAME
        assert pra == PROC_ARGS

    def test_close(self, xx):
        xx.close()
        assert xx.error_message == ""
        assert xx.curs is None
        assert xx.conn is None

    def test_close_rollback(self, xx):
        xx.close(commit=False)
        assert xx.error_message == ""
        assert xx.curs is None
        assert xx.conn is None

    def test_commit(self, xx):
        xx.error_message = "ERROR"
        xx.commit(reset_error_message=True)
        assert xx.error_message == ""

    def test_connect_create_cursor(self, xx):
        assert xx.connect() == ""
        assert isinstance(xx.conn, XxConn)
        assert isinstance(xx.curs, XxCurs)
        assert xx.error_message == ""

    def test_cursor_description(self, xx):
        assert xx.cursor_description() == XxCurs.description
        assert xx.error_message == ""

    def test_delete(self, xx):
        xx.delete('TABLE_NAME', {'chk': 33}, "GROUP BY z", {'bind': 99}, commit=True)
        assert xx.error_message == ""
        assert xx.curs
        assert 'DELETE ' in xx.curs.exec_sql
        assert 'TABLE_NAME' in xx.curs.exec_sql
        assert 'chk' in xx.curs.exec_sql
        assert "GROUP BY z" in xx.curs.exec_sql

    def test_delete_empty_chk_values(self, xx):
        xx.delete('TABLE_NAME', {})
        assert "chk_values cannot be None" in xx.error_message
        assert xx.curs

    def test_execute_sql(self, xx):
        xx.execute_sql('CREATE TABLE a')
        assert xx.error_message == ""
        assert xx.curs
        assert xx.curs.exec_sql == 'CREATE TABLE a'

    def test_execute_sql_action_script(self, xx):
        xx.execute_sql('-- SCRIPT')
        assert xx.error_message == ""
        assert xx.curs
        assert xx.curs.exec_sql == '-- SCRIPT'

    def test_execute_sql_bind_vars(self, xx):
        bind_vars = {'d': 1}
        xx.execute_sql('SELECT 1', bind_vars=bind_vars)
        assert xx.error_message == ""
        assert xx.curs
        assert xx.curs.exec_sql == 'SELECT 1'
        assert xx.curs.exec_bind_vars == bind_vars

    def test_execute_sql_bind_vars_in_pyformat(self, xx):
        xx.param_style = 'pyformat'
        bind_vars = {'d': 1}
        xx.execute_sql('SELECT 1', bind_vars=bind_vars)
        assert xx.error_message == ""
        assert xx.curs
        assert xx.curs.exec_sql == 'SELECT 1'
        assert xx.curs.exec_bind_vars == bind_vars

    def test_execute_sql_commit(self, xx):
        xx.execute_sql('CREATE TABLE a', commit=True)
        assert xx.error_message == ""
        assert xx.curs
        assert xx.curs.exec_sql == 'CREATE TABLE a'

    def test_execute_sql_exception_debug_cov(self, xx):
        xx.curs.execute = "InvalidCursMeth"
        xx.execute_sql('CREATE TABLE a')
        assert xx.error_message

    def test_fetch_all(self, xx):
        rows = xx.fetch_all()
        assert xx.error_message == ""
        assert isinstance(rows, list)
        assert rows is FETCH_ALL_VALUES

    def test_fetch_value(self, xx):
        col_val = xx.fetch_value(1)
        assert xx.error_message == ""
        assert col_val == FETCH_ALL_VALUES[0][1]

    def test_fetch_value_ex_cov(self, xx):
        xx.curs.fetchone = "InvalidCursorMeth"
        xx.fetch_value()
        assert xx.error_message

    def test_get_row_count(self, xx):
        assert xx.get_row_count() == 0

    def test_get_row_count_cursor_not_set(self, xx):
        xx.curs = None
        assert xx.get_row_count() == -1

    def test_get_row_count_after_fetch(self, xx):
        xx.fetch_value()
        assert xx.get_row_count() == 1

    def test_insert(self, xx):
        xx.insert('TABLE_NAME', {'chk': 33}, "RET_COL", commit=True)
        assert xx.error_message == ""
        assert xx.curs
        assert 'INSERT ' in xx.curs.exec_sql
        assert 'TABLE_NAME' in xx.curs.exec_sql
        assert 'chk' in xx.curs.exec_sql
        assert "RET_COL" in xx.curs.exec_sql

    def test_insert_empty_str_to_none(self, xx):
        col_values: dict[str, str | None] = {'chk': ""}
        xx.insert('TABLE_NAME', col_values, commit=True)
        assert xx.error_message == ""
        assert xx.curs
        assert 'INSERT ' in xx.curs.exec_sql
        assert 'TABLE_NAME' in xx.curs.exec_sql
        assert 'chk' in xx.curs.exec_sql
        assert "RET_COL" not in xx.curs.exec_sql
        assert col_values['chk'] is None

    def test_rollback(self, xx):
        xx.error_message = "ERROR"
        xx.rollback(reset_error_message=True)
        assert xx.error_message == ""

    def test_select(self, xx):
        xx.select('TABLE_NAME', (), {'chk': 3}, "GROUP BY z", {'bind': 99}, hints="HINTS")
        assert xx.error_message == ""
        assert xx.curs
        assert 'SELECT ' in xx.curs.exec_sql
        assert 'TABLE_NAME' in xx.curs.exec_sql
        assert 'chk' in xx.curs.exec_sql
        assert "GROUP BY z" in xx.curs.exec_sql
        assert "HINTS" in xx.curs.exec_sql

    def test_selected_column_names(self, xx):
        assert xx.selected_column_names() == [col_desc_tuple[0] for col_desc_tuple in XxCurs.description]

    def test_update(self, xx):
        xx.update('TABLE_NAME', {'col': 1}, {'chk': 3}, "EXTRA_WHERE", {'bind': 99})
        assert xx.error_message == ""
        assert xx.curs
        assert 'UPDATE ' in xx.curs.exec_sql
        assert 'TABLE_NAME' in xx.curs.exec_sql
        assert 'col' in xx.curs.exec_sql
        assert 'chk' in xx.curs.exec_sql
        assert "EXTRA_WHERE" in xx.curs.exec_sql

    def test_update_empty_chk_values(self, xx):
        xx.update('TABLE_NAME', {})
        assert "cannot be empty" in xx.error_message
        assert xx.curs

    def test_upsert(self, xx):
        xx.upsert('TABLE_NAME', {'col': 1}, {'chk': 3}, "EXTRA_WHERE", {'bind': 99})
        assert xx.error_message == ""
        assert xx.curs
        assert 'UPDATE ' in xx.curs.exec_sql
        assert 'TABLE_NAME' in xx.curs.exec_sql
        assert 'col' in xx.curs.exec_sql
        assert 'chk' in xx.curs.exec_sql
        assert "EXTRA_WHERE" in xx.curs.exec_sql

    def test_upsert_returning(self, xx):
        xx.upsert('TABLE_NAME', {'col': 1}, {'chk': 3}, "EXTRA_WHERE", {'bind': 99}, returning_column='RET_COL')
        assert xx.error_message == ""
        assert xx.curs
        assert 'SELECT ' in xx.curs.exec_sql
        assert 'TABLE_NAME' in xx.curs.exec_sql
        assert 'col' not in xx.curs.exec_sql
        assert 'chk' in xx.curs.exec_sql
        assert "EXTRA_WHERE" in xx.curs.exec_sql
        assert "RET_COL" in xx.curs.exec_sql

    def test_upsert_insert(self, xx):
        xx.curs.fetchone = lambda: (0, )      # force SELECT COUNT() to return zero/0
        xx.upsert('TABLE_NAME', {'col': 1}, {'chk': 3}, "EXTRA_WHERE", {'bind': 99})
        assert xx.error_message == ""
        assert xx.curs
        assert 'INSERT ' in xx.curs.exec_sql
        assert 'TABLE_NAME' in xx.curs.exec_sql
        assert 'col' in xx.curs.exec_sql
        assert 'chk' in xx.curs.exec_sql
        assert "EXTRA_WHERE" not in xx.curs.exec_sql

    def test_upsert_err_multiple(self, xx):
        xx.curs.fetchone = lambda: (2, )      # force SELECT COUNT() to return 2 records
        xx.upsert('TABLE_NAME', {'col': 1}, {'chk': 3}, "EXTRA_WHERE", {'bind': 99}, multiple_row_update=False)
        assert "returned 2" in xx.error_message

    def test_upsert_err_negative(self, xx):
        xx.curs.fetchone = lambda: (-3, )      # force SELECT COUNT() to return -3
        xx.upsert('TABLE_NAME', {'col': 1}, {'chk': 3}, "EXTRA_WHERE", {'bind': 99})
        assert "returned -3" in xx.error_message
