"""测试用的 lru 垫片（PyPI 的 lru-dict 在 Windows + Python 3.13 上编译失败）.

只实现 Home Assistant 模板缓存用到的那部分接口，放在 tools/_stubs 下，
仅通过 PYTHONPATH 注入给冒烟测试，不随集成发布。
"""
from __future__ import annotations

from collections import OrderedDict
from typing import Any


class LRU:
    def __init__(self, size: int) -> None:
        self._size = int(size)
        self._data: OrderedDict[Any, Any] = OrderedDict()

    # ---------------------------------------------------------- 映射协议
    def __getitem__(self, key: Any) -> Any:
        value = self._data[key]
        self._data.move_to_end(key)
        return value

    def __setitem__(self, key: Any, value: Any) -> None:
        self._data[key] = value
        self._data.move_to_end(key)
        while len(self._data) > self._size:
            self._data.popitem(last=False)

    def __delitem__(self, key: Any) -> None:
        del self._data[key]

    def __contains__(self, key: Any) -> bool:
        return key in self._data

    def __len__(self) -> int:
        return len(self._data)

    def __iter__(self):
        return iter(self._data)

    def __repr__(self) -> str:  # pragma: no cover - 调试用
        return f"LRU({self._size}, {dict(self._data)!r})"

    # ---------------------------------------------------------- 额外方法
    def get(self, key: Any, default: Any = None) -> Any:
        return self._data.get(key, default)

    def keys(self):
        return self._data.keys()

    def values(self):
        return self._data.values()

    def items(self):
        return self._data.items()

    def clear(self) -> None:
        self._data.clear()

    def popitem(self) -> tuple[Any, Any]:
        return self._data.popitem(last=False)

    def set_size(self, size: int) -> None:
        self._size = int(size)
