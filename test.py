"""

https://bpsdoha.com/api/circulars-search?page=1&size=12&category=1
https://bpsdoha.com/api/circulars-search?page=1&size=12


categories:
1 - general
2 - exam
3 - ptm
4 - general (25-26)
5 - sqp
"""

import requests

params = {
    "page": 2,
    "size": 50,
    "category": 1,
}

# e = requests.get("https://bpsdoha.com/api/circulars-search", params=params)

# print(e.json())

import pybpsapi.main

session = pybpsapi.API()
print(session.list_(3))