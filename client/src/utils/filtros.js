/** Ano de um código de edital ("2026-098" → "2026"). */
export function anoDoCodigo(codigo) {
  return codigo ? String(codigo).slice(0, 4) : ''
}

/** Valores distintos, do mais recente para o mais antigo. */
export function distintosDecrescentes(valores) {
  return [...new Set(valores.filter(Boolean))].sort((a, b) => b.localeCompare(a))
}

/** Ano padrão do filtro: o ano corrente do servidor, se tiver registros; senão o mais recente. */
export function anoPadrao(anos, hoje) {
  const atual = anoDoCodigo(hoje)
  return anos.includes(atual) ? atual : (anos[0] ?? TODOS)
}

export const TODOS = 'todos'
