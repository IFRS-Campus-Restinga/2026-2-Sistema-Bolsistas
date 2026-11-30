import { StatusPill } from './Badge'
import { IFLogo } from './IFLogo'
import { IconCheckCircle, IconXCircle } from './Icons'
import { formatarData } from '../utils/dataHora'

const SELO = {
  success: 'border-emerald-200 bg-emerald-50 text-emerald-800',
  danger: 'border-red-200 bg-red-50 text-red-800',
  warning: 'border-amber-200 bg-amber-50 text-amber-800',
}

// Inscrição e recurso mandam a data pura; a frequência manda data e hora já formatadas.
const emissao = (valor) => (/^\d{4}-\d{2}-\d{2}$/.test(valor) ? formatarData(valor) : valor)

/**
 * Comprovante (inscrição, recurso e frequência mensal) como no protótipo, com os dados que
 * o backend monta para a tela e para o PDF (`comprovante` da API). Campos opcionais da
 * frequência: `selo` (resultado), `checklist` (critérios), `observacao`, `declaracao`
 * (termo aceito por quem emitiu) e `anulado` (mês reaberto).
 */
export function Comprovante({ dados }) {
  const anulado = dados.anulado
  return (
    <div
      className={`relative overflow-hidden rounded-xl border border-gray-200 ${anulado ? 'opacity-80' : ''}`}
    >
      {anulado && (
        <div className="pointer-events-none absolute inset-0 z-10 flex items-center justify-center">
          <span className="-rotate-12 rounded-lg border-4 border-red-500/70 px-6 py-2 text-2xl font-black tracking-widest text-red-500/70">
            ANULADO
          </span>
        </div>
      )}
      <div className="flex items-center justify-between gap-4 bg-gray-50 px-5 py-4">
        <div className="flex items-center gap-3">
          <IFLogo size={30} />
          <div>
            <div className="text-sm font-semibold text-gray-900">{dados.titulo}</div>
            <div className="text-xs text-gray-500">IFRS · Campus Restinga</div>
          </div>
        </div>
        <div className="text-right">
          <div className="text-2xs text-gray-500">Protocolo</div>
          <div className="font-mono text-sm font-semibold tracking-wide text-gray-900">
            {dados.protocolo}
          </div>
        </div>
      </div>
      {dados.selo && (
        <div className={`border-y px-5 py-2.5 text-[13px] font-semibold ${SELO[dados.selo.tom]}`}>
          {dados.selo.texto}
        </div>
      )}
      <dl className="grid grid-cols-2 gap-x-6 gap-y-3 px-5 py-4">
        {dados.linhas.map((linha) => (
          <div key={linha.rotulo} className="min-w-0">
            <dt className="text-xs text-gray-500">{linha.rotulo}</dt>
            <dd className="mt-0.5 text-sm font-medium text-gray-900">{linha.valor}</dd>
          </div>
        ))}
        {dados.situacao && (
          <div className="min-w-0">
            <dt className="text-xs text-gray-500">Situação</dt>
            <dd className="mt-0.5">
              <StatusPill status={dados.situacao.status} label={dados.situacao.rotulo} />
            </dd>
          </div>
        )}
      </dl>
      {dados.checklist?.length > 0 && (
        <div className="border-t border-dashed border-gray-200 px-5 py-3">
          <div className="mb-1.5 text-xs text-gray-500">Respostas do formulário</div>
          <ul className="m-0 list-none space-y-1 p-0">
            {dados.checklist.map((criterio) => (
              <li
                key={criterio.rotulo}
                className="flex items-center gap-2 text-[13px] text-gray-700"
              >
                {criterio.ok ? (
                  <IconCheckCircle size={14} className="text-emerald-600" />
                ) : (
                  <IconXCircle size={14} className="text-red-600" />
                )}
                <span className="flex-1">{criterio.rotulo}</span>
                <span
                  className={`text-xs font-semibold ${criterio.ok ? 'text-emerald-700' : 'text-red-700'}`}
                >
                  {criterio.ok ? 'Sim' : 'Não'}
                </span>
              </li>
            ))}
          </ul>
        </div>
      )}
      {[dados.observacao, ...(dados.observacoes ?? [])]
        .filter((observacao) => observacao?.texto)
        .map((observacao) => (
          <div key={observacao.titulo} className="border-t border-dashed border-gray-200 px-5 py-3">
            <div className="mb-1 text-xs text-gray-500">{observacao.titulo}</div>
            <p className="text-[13px] whitespace-pre-line text-gray-700">{observacao.texto}</p>
          </div>
        ))}
      {dados.documentos?.length > 0 && (
        <div className="border-t border-dashed border-gray-200 px-5 py-3">
          <div className="mb-1.5 text-xs text-gray-500">Documentos anexados</div>
          <ul className="m-0 list-none space-y-1 p-0">
            {dados.documentos.map((documento) => (
              <li key={documento} className="flex items-center gap-2 text-sm text-gray-700">
                <IconCheckCircle size={14} className="text-brand" /> {documento}
              </li>
            ))}
          </ul>
        </div>
      )}
      {dados.declaracao && (
        <div className="border-t border-gray-200 bg-gray-50/40 px-5 py-3">
          <div className="mb-1 text-xs text-gray-500">Declaração de responsabilidade</div>
          <p className="text-[13px] leading-relaxed text-gray-700 italic">
            “{dados.declaracao.texto}”
          </p>
          <p className="mt-1.5 text-xs text-gray-500">
            Aceita eletronicamente por{' '}
            <strong className="text-gray-700">{dados.declaracao.por}</strong> em{' '}
            {dados.declaracao.em}
          </p>
        </div>
      )}
      {anulado && (
        <div className="border-t border-red-200 bg-red-50/60 px-5 py-3 text-xs text-red-800">
          Anulado por <strong>{anulado.por}</strong> em {anulado.em}. Motivo: {anulado.motivo}
        </div>
      )}
      <div className="flex justify-between gap-3 border-t border-gray-100 bg-gray-50/60 px-5 py-2.5 text-2xs text-gray-500">
        <span>{dados.rodape}</span>
        <span>Emitido em {emissao(dados.emitido_em)}</span>
      </div>
    </div>
  )
}
