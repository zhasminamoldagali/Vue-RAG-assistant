"""Общие фикстуры: маленькая синтетическая документация, ничего не требует сети."""
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from vue_rag.docs import DocStore  # noqa: E402
from vue_rag.retrieval import HashEmbedder, Retriever, VectorIndex, make_qdrant_client  # noqa: E402
from vue_rag.tools import DocTools  # noqa: E402

COMPUTED = """---
outline: deep
---

# Computed Properties {#computed-properties}

## Basic Example {#basic-example}

In-template expressions are very convenient, but complex logic belongs in a computed property.

```js
const publishedBooksMessage = computed(() => {
  return author.books.length > 0 ? 'Yes' : 'No'
})
```

## Computed Caching vs. Methods {#computed-caching-vs-methods}

Computed properties are cached based on their reactive dependencies.
A method invocation will always run the function whenever a re-render happens.

### Writable Computed {#writable-computed}

Computed properties are by default getter-only. You can provide a setter.

```js
# this is not a heading, it is inside a code block
const fullName = computed({ get() {}, set(v) {} })
```
"""

PROPS = """# Props {#props}

## Props Declaration {#props-declaration}

Vue components require explicit props declaration with defineProps.

```vue
<script setup>
const props = defineProps(['foo'])
</script>
```

## One-Way Data Flow {#one-way-data-flow}

All props form a one-way-down binding between the child property and the parent one.
"""

SLOTS = """# Slots {#slots}

## Named Slots {#named-slots}

A slot outlet with a name attribute is a named slot: `<slot name="header">`.
"""

LONG_CODE = "# Long {#long}\n\n## Big Example {#big}\n\nIntro text here.\n\n```js\n" + \
    "\n".join(f"const variable_{i} = someFunctionCall({i}, 'padding padding padding')" for i in range(60)) + \
    "\n```\n\nAfter the code.\n"

FILES = {
    "guide/essentials/computed.md": COMPUTED,
    "guide/components/props.md": PROPS,
    "guide/components/slots.md": SLOTS,
    "api/long.md": LONG_CODE,
    "index.md": "---\ntitle: Vue.js\n---\n\n<Home />\n",
    "ru/guide/introduction.md": "# Введение\n\nПеревод — должен быть отброшен.\n",
}


@pytest.fixture
def store():
    return DocStore(FILES)


@pytest.fixture
def tools(store):
    return DocTools(store, Retriever(store))


@pytest.fixture
def hybrid_tools(store):
    """Полный конвейер: Qdrant в памяти + офлайн-эмбеддер."""
    vec = VectorIndex(make_qdrant_client(url=":memory:", path=""), HashEmbedder(), "test")
    vec.build(store.chunks)
    return DocTools(store, Retriever(store, vec))
