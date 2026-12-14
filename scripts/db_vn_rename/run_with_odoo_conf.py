"""Run db_vn_rename_cli.py with the libpq settings of an odoo.conf (inside a container).

Usage: python3 run_with_odoo_conf.py /etc/odoo/odoo.conf <cli args...>
The password is passed through the environment only and never printed.
"""
import configparser
import os
import runpy
import sys

conf = configparser.ConfigParser(interpolation=None)
conf.read(sys.argv[1])
opts = conf["options"]
for env, key in (("PGHOST", "db_host"), ("PGPORT", "db_port"), ("PGUSER", "db_user"),
                 ("PGPASSWORD", "db_password"), ("PGDATABASE", "db_name")):
    value = opts.get(key, "")
    if value and value != "False":
        os.environ[env] = value
here = os.path.dirname(os.path.abspath(__file__))
sys.argv = [os.path.join(here, "db_vn_rename_cli.py"), *sys.argv[2:]]
runpy.run_path(sys.argv[0], run_name="__main__")
