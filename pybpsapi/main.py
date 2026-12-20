import pickle
import warnings
import httpx
import sqlite3
import os
from bs4 import BeautifulSoup

_min_category_id = 23

class API:
    """Methods which communicate with the API"""

    def __init__(self):
        self.base_url = "https://www.bpsdoha.com"
        self.api_url = self.base_url + "/api"
        self.category_list = []
        pass


    def _build_search_params(self, page: int, size: int, category: int | str = None, query: str = None) -> dict | None:
        if not 6 <= size <= 48:
            warnings.warn("Parameter size is not between (inclusive) 6 and 48.")
        params = {
            "page": page,
            "size": size,  # 6 to 36
        }

        # If a specific category is mentioned, and it isn't "All categories"
        if category is not None and category != "All categories":
            if type(category) is str:
                params['category'] = self._get_category_id(category)
            else:
                params['category'] = category

        # If a specific query is included
        if query is not None:
            if len(query) > 200:
                warnings.warn("Parameter query is too long (max 200). It likely will be truncated by the server.")
            params['q'] = query

        return params

    def _validate_circular_response(self, response) -> bool:
        """
        Validate the API response for /api/circulars from the server
        """
        if response.status_code != 200:
            return False

        return True



    def _get_category_id(self, category: str | int) -> int | None:
        if type(category) is int:
            return category

        manual_mapping = {
            "general": "Academic Year 2026-27",
            "exam": "Exam Time Table & Syllabus 2026-27",
            "ptm": "PTM 2026-27"
        }

        categories = self.categories()
        # TODO improve this
        # Create a list of {"category name": int_category_id}
        category_list_inversed = {}
        for category_id, category_name in categories.items():
            category_list_inversed[category_name] = category_id

        for key, value in manual_mapping.items():
            category_list_inversed[key] = category_list_inversed[value]

        return category_list_inversed.get(category)




    def categories(self):
        res = httpx.get(f"{self.base_url}/circular-categories?limit=99999")
        return_dict = res.json()
        self.category_list = return_dict['docs']

        return return_dict

    # /latest endpoint
    def latest(self, category: str | int = None) -> dict | None:
        res = httpx.get(f"{self.api_url}/circulars")

        if not self._validate_circular_response(res):
            warnings.warn("Invalid API response")
            return


        resp_json = res.json().get("docs")

        # If we have a required category listed, we need to search for it manually
        # and find the first available result and stop there
        # If no result is found (no circulars), return None
        if category is not None:
            category_id = self._get_category_id(category)

            # Find the first circular of this category ID
            # The Category ID is at circular[category][id]
            for circular in resp_json:
                if int(circular.get("category").get("id")) == int(category_id):
                    return circular
            else:
                return None
        else:

            return res.json().get("docs")[0]


    # /list endpoint
    def list_(self, category: str | int = None, amount: int = None) -> list | None:
        resp = httpx.get(f"{self.api_url}/circulars", params={"limit": 999999})
        resp_json = resp.json()

        # If the server's response is bad, stop
        if not self._validate_circular_response(resp_json):
            return None

        # The list of circulars is available at resp['docs']
        circular_list = resp_json['docs']

        # FILTER: category | filter our circular list for only that category
        if category is not None:
            category_id = self._get_category_id(category)

            # Items where circular['category']['id'] is equal to our target category ID
            circular_list = [item for item in circular_list if item["category"]["id"] == category_id]

        # FILTER: amount (no. of circulars) | return only that amount if possible.
        if amount is not None:
            if amount > len(circular_list):
                warnings.warn("Amount exceeds the number of available circulars. Returning all")

            # Return the first amount elements, if circular_list is smaller than amount, return all
            return circular_list[:min(amount, len(circular_list))]

        # Base case: return all circulars
        return circular_list





    # /search endpoint
    def search(self, query: str | int, category: int | str = None, amount: int = 1) -> dict | None:

        params = {
            "page": 1,
            "size": amount,  # server respects only 6 to 36
            "q": query
        }

        # If a specific category is mentioned, and it isn't "All categories"
        if category is not None and category != "All categories":
            params['category'] = self._get_category_id(category)

        # If a specific query is included
        if len(query) > 200:
            warnings.warn("Parameter query is too long (max 200). It likely will be truncated by the server.")

        resp = httpx.get(f"{self.api_url}/circulars", params=params)

        if not self._validate_circular_response(resp):
            return None

        resp_json = resp.json()
        if len(resp_json.get("docs")) == 0:
            return None



    # /getpng endpoint
    def getpng(self, url: str) -> list | None:
        pass



class CircularChecker:
    def __init__(
            self, category: str | int = None,
            api_url: str = "https://bpsapi.rajtech.me/",
            fallback_api_url: str = None,
            cache_method: str = 'pickle', **kwargs
    ):
        self.api_url = api_url
        self.fallback_api_url = fallback_api_url
        self.category = category
        self.cache_method = cache_method
        # internal cache key used for storage (DB/pickle). Use a stable string instead of None
        self._category_key = str(self.category) if self.category is not None else '__ALL__'

        # Get category names from API
        del category # To avoid confusion with self.category
        categories = self._send_api_request("categories")

        # If this circular checker is supposed to be for a specific category of circulars only
        # Check if the category name or id is valid
        if self.category is not None:
            if type(self.category) is int:
                if not _min_category_id <= self.category:
                    raise ValueError("Invalid category Number")
            else:   # If category name is passed
                if self.category not in categories:
                    raise ValueError(f"Invalid category Name ({self.category})."
                                     f"Allowed are {categories}")

        # Check if all required variables for each cache method are passed in kwargs
        # And create a pickle file or database file on disk (sqlite) if it doesn't exist
        # For the sqlite cache method
        if self.cache_method == "sqlite":
            try:
                self.db_name = kwargs['db_name']
                self.db_path = kwargs['db_path']
                self.db_table = kwargs['db_table']
            except KeyError:
                raise ValueError(
                    "Invalid Database Parameters. One of db_name, db_path, db_table not passed into kwargs")

            # Create local db if it does not exist
            if not os.path.exists(self.db_path):
                os.makedirs(self.db_path, exist_ok=True)

        # For the mysql/mariadb cache method
        elif self.cache_method == "mysql":
            try:
                self.db_name = kwargs['db_name']
                self.db_user = kwargs['db_user']
                self.db_host = kwargs['db_host']
                self.db_port = kwargs['db_port']
                self.db_password = kwargs['db_password']
                self.db_table = kwargs['db_table']

            except KeyError:
                raise ValueError(
                    "Invalid Database Parameters. One of db_name, db_user, db_host, db_port, db_password, db_table not passed into kwargs")

        # For the pickle cache method
        elif self.cache_method == 'pickle':
            try:
                self.cache_file = kwargs['cache_file']
            except KeyError:
                raise ValueError("Invalid cache file path")

            if not os.path.exists(self.cache_file):
                with open(self.cache_file, 'wb') as f:
                    f.write(pickle.dumps({}))

        else:
            raise ValueError("Invalid cache method. Only mysql, sqlite, pickle allowed")

        # For sqlite and mysql, create a table if it doesn't exist in the database
        if self.cache_method in ('sqlite', 'mysql'):
            con, cur = self._get_db()

            cur.execute(
                f"""
            CREATE TABLE IF NOT EXISTS  {self.db_table}  (
                category	TEXT PRIMARY KEY NOT NULL UNIQUE,
                latest_circular_id	INTEGER
            )
            """
            )
            con.commit()
            con.close()

        if self.get_cache() is None:
            self.check()

    def _send_api_request(self, endpoint: str, fallback=False) -> dict:
        try:
            api_url = self.fallback_api_url if fallback else self.api_url
            if requests is None:
                raise ImportError("requests is required to send API requests")
            request = requests.get(api_url + endpoint, timeout=5)
            json = request.json()
        except requests.exceptions.ConnectionError:
            if fallback:
                raise ConnectionError("Both API URLs are down")
            if self.fallback_api_url:
                warnings.warn("API is down. Trying fallback API URL")
                return self._send_api_request(endpoint, True)
            else:
                raise ConnectionError("API is down")

        return json['data']

    def _get_db(self):
        if self.cache_method == 'mysql':
            if mysql_connector is None:
                raise ImportError("mysql.connector is required for mysql cache_method")
            con = mysql_connector.connect(
                host=self.db_host, port=int(self.db_port), password=self.db_password,
                user=self.db_user, database=self.db_name,
            )
            cur = con.cursor()

        elif self.cache_method == 'sqlite':
            con = sqlite3.connect(os.path.join(self.db_path, f"{self.db_name}.db"))
            cur = con.cursor()
        else:
            raise ValueError("Method not supported for this cache method")

        return con, cur


    # Method to retrieve cache from the database
    def get_cache(self) -> int | None:
        res = None
        if self.cache_method in ('sqlite', 'mysql'):
            con, cur = self._get_db()

            if self.cache_method == 'mysql':
                cur.execute(f"SELECT latest_circular_id FROM {self.db_table} WHERE category = %s", (self._category_key,))
            else:
                cur.execute(f"SELECT latest_circular_id FROM {self.db_table} WHERE category = ?", (self._category_key,))

            row = cur.fetchone()
            con.close()

            if row is not None:
                res = row[0]

        elif self.cache_method == 'pickle':
            try:
                with open(self.cache_file, 'rb') as f:
                    data = pickle.load(f)
            except (EOFError, FileNotFoundError):
                data = None

            if isinstance(data, dict):
                res = data.get(self._category_key)
            else:
                # backward compatibility: single int value
                res = data
        else:
            raise ValueError("Method not supported for this cache method")

        if res is not None:
            try:
                res = int(res)
            except (TypeError, ValueError):
                res = None

        return res

    def _set_cache(self, circular_id: int):

        if self.cache_method in ('sqlite', 'mysql'):
            con, cur = self._get_db()
            # cur.execute(f"DELETE FROM {self.db_table} WHERE category = ?", (self.cate))

            if self.cache_method == 'mysql':
                query = f"REPLACE INTO {self.db_table} (category, latest_circular_id) VALUES (%s, %s)"
                cur.execute(query, (self._category_key, circular_id,))
            else:
                query = f"REPLACE INTO {self.db_table} (category, latest_circular_id) VALUES (?, ?)"
                cur.execute(query, (self._category_key, circular_id,))

            con.commit()
            con.close()

        elif self.cache_method == 'pickle':
            # keep a dict of category_key -> circular_id
            data = {}
            try:
                if os.path.exists(self.cache_file):
                    with open(self.cache_file, 'rb') as f:
                        existing = pickle.load(f)
                        if isinstance(existing, dict):
                            data = existing
                        elif isinstance(existing, int):
                            data = {'__ALL__': existing}
            except Exception:
                data = {}

            data[self._category_key] = circular_id
            with open(self.cache_file, 'wb') as f:
                f.write(pickle.dumps(data))


    # Method to check for new circulars
    def check(self) -> list[dict] | list:

        if (cached_circular_id := self.get_cache()) is not None:
            res = self._send_api_request(f'new-circulars/{cached_circular_id}')
        else:
            res = self._send_api_request('new-circulars/')
        # it's sorted in descending order

        # If the API found new circulars
        if len(res) > 0:
            # If this circular-checker is meant for only one category,
            # filter first so we can set a per-category cache based on that category only
            if self.category is not None:
                def _matches_category(c):
                    cat = c.get('category')
                    if isinstance(self.category, int):
                        try:
                            return int(cat) == self.category
                        except Exception:
                            return False
                    else:
                        return str(cat) == str(self.category)

                filtered = [c for c in res if _matches_category(c)]

                if cached_circular_id is None:
                    # initial run: initialize cache for this category and don't return historical items
                    if filtered:
                        try:
                            self._set_cache(filtered[0]['id'])
                        except Exception:
                            pass
                        return []
                    else:
                        try:
                            self._set_cache(res[0]['id'])
                        except Exception:
                            pass
                        return []

                # subsequent runs: if there are matching items, update cache to newest matching id and return them
                if filtered:
                    try:
                        self._set_cache(filtered[0]['id'])
                    except Exception:
                        pass

                    for circular in filtered:
                        del circular['category']

                    filtered.reverse()
                    return filtered

                # no new items for this category
                return []

            # global checker (no specific category)
            try:
                self._set_cache(res[0]['id'])
            except Exception:
                pass

            if cached_circular_id is None:
                return []

            res.reverse()
        return res


    # Close connections when object is deleted
    # def __del__(self):
    #
    #     if hasattr(self, '_con'):
    #         self._con.close()


class CircularCheckerGroup:
    def __init__(self, *circular_checkers: CircularChecker):
        self._checkers = []

        # Add each checker to self._checkers
        for checker in circular_checkers:
            if type(checker) is not CircularChecker:
                raise ValueError("Invalid CircularChecker Object")
            self._checkers.append(checker)


    # Method to add a circular checker to this group
    def add(self, checker: CircularChecker, *circular_checkers: CircularChecker):
        self._checkers.append(checker)

        for checker in circular_checkers:
            if type(checker) is not CircularChecker:
                raise ValueError("Invalid CircularChecker Object")
            self._checkers.append(checker)

    # Method to create a circular checker and add it to the group
    def create(self, category, url: str = "https://bpsapi.rajtech.me/", cache_method=None, **kwargs):
        checker = CircularChecker(category, api_url=url, cache_method=cache_method, **kwargs)
        self._checkers.append(checker)

    # Method to check for new circulars in each one of the checkers
    def check(self) -> dict[list[dict], ...] | dict:
        return_dict = {}
        for checker in self._checkers:
            return_dict[checker.category] = checker.check()
        return return_dict

    #
    # def __del__(self):
    #     for checker in self._checkers:
    #         del checker
