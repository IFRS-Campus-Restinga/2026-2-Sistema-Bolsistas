import { useState } from 'react'
import { baixarComprovanteDesligamento } from '../utils/comprovante'
import { ComprovanteModal } from './ComprovanteModal'

/**
 * Abre o comprovante de um pedido de desligamento (bolsista, coordenador e área).
 *
 * Uso:
 *   const [verComprovante, comprovante] = useComprovanteDesligamento()
 *   <Button onClick={() => verComprovante(pedido)} />
 *   {comprovante}
 */
export function useComprovanteDesligamento() {
  const [pedido, setPedido] = useState(null)
  const modal = pedido ? (
    <ComprovanteModal
      dados={pedido.comprovante}
      onBaixar={() => baixarComprovanteDesligamento(pedido.id, pedido.protocolo)}
      onFechar={() => setPedido(null)}
    />
  ) : null
  return [setPedido, modal]
}
