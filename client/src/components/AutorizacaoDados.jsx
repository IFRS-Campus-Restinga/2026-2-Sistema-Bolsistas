import { formatarData } from '../utils/dataHora'
import { IconCheckCircle } from './Icons'

/**
 * Autorização do uso dos dados pessoais e bancários: no primeiro salvamento o aluno marca o
 * aceite (o texto vem do servidor); depois, só mostra quando foi dado.
 */
export function AutorizacaoDados({ autorizadoEm, texto, aceite, onChange, disabled }) {
  if (autorizadoEm) {
    return (
      <p className="mb-4 flex items-start gap-2 text-xs text-gray-500" title={texto}>
        <IconCheckCircle size={14} className="mt-px shrink-0 text-brand" />
        Você autorizou o uso dos seus dados para o pagamento e os relatórios em{' '}
        {formatarData(autorizadoEm)}.
      </p>
    )
  }
  return (
    <label className="mb-4 flex cursor-pointer items-start gap-2.5 rounded-lg border border-gray-200 p-3 text-[13px] leading-relaxed text-gray-700">
      <input
        type="checkbox"
        checked={aceite}
        disabled={disabled}
        onChange={(e) => onChange(e.target.checked)}
        className="mt-1 accent-[var(--color-if-green)]"
      />
      <span>{texto}</span>
    </label>
  )
}
