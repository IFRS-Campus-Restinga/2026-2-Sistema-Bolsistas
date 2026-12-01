import { Button } from './Button'

/**
 * Paginação como no protótipo: "Anterior · Página X de Y · Próxima", alinhada à direita.
 * Some quando há uma página só.
 */
export function Paginacao({ pagina, porPagina, totalItens, onMudar }) {
  const totalPaginas = Math.max(1, Math.ceil(totalItens / porPagina))
  if (totalPaginas <= 1) return null

  return (
    <nav
      className="mt-3 flex items-center justify-end gap-2 text-[13px] text-gray-500"
      aria-label="Paginação"
    >
      <Button size="sm" disabled={pagina === 1} onClick={() => onMudar(pagina - 1)}>
        Anterior
      </Button>
      <span className="tabular-nums">
        Página {pagina} de {totalPaginas}
      </span>
      <Button size="sm" disabled={pagina === totalPaginas} onClick={() => onMudar(pagina + 1)}>
        Próxima
      </Button>
    </nav>
  )
}
