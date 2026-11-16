import { useEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { GLOSSARIO } from '../utils/glossario'
import { IconInfo } from './Icons'

/**
 * Termo do domínio com a explicação do glossário (#517), como no protótipo: sublinhado
 * pontilhado e uma dica que abre ao passar o mouse, focar ou clicar.
 *
 * Uso: <Termo id="homologacao" /> ou <Termo id="recurso">recursos</Termo>
 */
export function Termo({ id, children }) {
  const entrada = GLOSSARIO[id]
  const ref = useRef(null)
  const [posicao, setPosicao] = useState(null)

  const abrir = () => {
    const caixa = ref.current?.getBoundingClientRect()
    if (caixa) {
      setPosicao({
        top: caixa.bottom + 6,
        left: Math.min(Math.max(8, caixa.left), window.innerWidth - 288),
      })
    }
  }
  const fechar = () => setPosicao(null)

  useEffect(() => {
    if (!posicao) return undefined
    window.addEventListener('scroll', fechar, true)
    window.addEventListener('resize', fechar)
    return () => {
      window.removeEventListener('scroll', fechar, true)
      window.removeEventListener('resize', fechar)
    }
  }, [posicao])

  if (!entrada) return children ?? null

  return (
    <>
      <span
        ref={ref}
        tabIndex={0}
        role="button"
        aria-label={`O que é ${entrada.termo}?`}
        onMouseEnter={abrir}
        onMouseLeave={fechar}
        onFocus={abrir}
        onBlur={fechar}
        onClick={(evento) => {
          evento.stopPropagation()
          if (posicao) fechar()
          else abrir()
        }}
        className="inline-flex cursor-help items-baseline gap-0.5 underline decoration-gray-300 decoration-dotted underline-offset-[3px] outline-none focus-visible:rounded focus-visible:ring-2 focus-visible:ring-gray-300"
      >
        {children ?? entrada.termo}
        <IconInfo size={11} className="relative top-px shrink-0 text-gray-400" />
      </span>
      {posicao &&
        createPortal(
          <span
            role="tooltip"
            className="pointer-events-none fixed z-[60] block w-72 rounded-lg bg-gray-900 px-3 py-2.5 text-left text-xs leading-relaxed font-normal text-gray-200 shadow-lg"
            style={{ top: posicao.top, left: posicao.left }}
          >
            <span className="mb-0.5 block font-semibold text-white">{entrada.termo}</span>
            {entrada.def}
          </span>,
          document.body
        )}
    </>
  )
}
