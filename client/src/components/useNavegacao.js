import { createContext, useContext, useEffect } from 'react'

export const NavegacaoContext = createContext({ definirDetalhe: () => {} })

/**
 * Acrescenta um nível ao breadcrumb enquanto a tela de detalhe estiver aberta
 * (ex.: o nome do projeto em Meus projetos). Some quando a tela sai.
 */
export function useDetalheNoBreadcrumb(rotulo) {
  const { definirDetalhe } = useContext(NavegacaoContext)
  useEffect(() => {
    definirDetalhe(rotulo || null)
    return () => definirDetalhe(null)
  }, [rotulo, definirDetalhe])
}
