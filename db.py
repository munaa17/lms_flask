import oracledb

def get_connection():
        conn = oracledb.connect(
            user="library",
            password="library123",
            dsn="localhost:1521/XEPDB1"
        )
        return conn