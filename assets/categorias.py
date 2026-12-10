# 4ª meta-tool `categories` para o Code Mode (fastmcp 4.2.x). discovery_tools recebe FÁBRICAS:
# uma função que recebe get_catalog e devolve um Tool. Cada tool ganha tags com a categoria (tags={"lente"}).
from fastmcp import Context
from fastmcp.tools import Tool

def categories(get_catalog) -> Tool:
    async def categories(name: str | None = None, ctx: Context = None) -> str:  # ctx tipado: obrigatório
        """Lista as categorias de tools; com name, lista as tools daquela categoria (list tool categories)."""
        catalogo = await get_catalog(ctx)
        por_cat: dict[str, list] = {}
        for t in catalogo:
            for tag in (t.tags or {"outros"}):
                por_cat.setdefault(tag, []).append(t)
        if name is None:
            return "\n".join(f"- {c} ({len(ts)})" for c, ts in sorted(por_cat.items()))
        ts = por_cat.get(name.lower())
        if not ts:
            return f"Categoria '{name}' não existe. Categorias: {', '.join(sorted(por_cat))}"
        return "\n".join(f"- {t.name}: {(t.description or '').splitlines()[0][:200]}" for t in ts)
    return Tool.from_function(fn=categories, name="categories")
