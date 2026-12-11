-- Roda o filtro em SPHINX_ROLES_FILTRO em cada texto do JSON em
-- SPHINX_ROLES_AMOSTRAS, cada um como documento próprio, e devolve uma Div
-- por texto, na ordem do JSON (ver tests/test_docs_papeis_sphinx.py). O
-- `Pandoc` daqui é local, para não entrar no ambiente do filtro.
local function Pandoc(_)
    local arquivo = assert(io.open(os.getenv("SPHINX_ROLES_AMOSTRAS"), "r"))
    local textos = pandoc.json.decode(arquivo:read("a"), false)
    arquivo:close()
    local filtro = os.getenv("SPHINX_ROLES_FILTRO")
    local blocos = pandoc.Blocks({})
    for i, texto in ipairs(textos) do
        local ok, convertido = pcall(pandoc.utils.run_lua_filter, pandoc.read(texto, "markdown"), filtro)
        if not ok then
            error(("amostra %d, %q: %s"):format(i, texto, tostring(convertido)), 0)
        end
        blocos:insert(pandoc.Div(convertido.blocks))
    end
    return pandoc.Pandoc(blocos)
end

return { { Pandoc = Pandoc } }
