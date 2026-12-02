import { Badge, Btn, Field, Tile, rm } from './lib'
import { fmtInt } from './format'

// Member phone: typed in any format and checked with the button. Not found → error, and the
// customer can join here (free, or the owner's membership fee is added to this bill).
export function MemberBox({ b, phoneIn, setPhoneIn, check, clear, joinName, setJoinName, onJoin, who = 'you' }) {
  const fee = Number(b.join_fee)
  const feeText = fee > 0 ? `Membership fee ${rm(b.join_fee)} is added to this bill.` : 'Joining is free.'
  const rate = `Earn 1 point for every RM${b.rm_per_point} spent.`
  if (b.member) {
    return (
      <div className="qs-opt"><Tile icon="person-badge-fill" /><span className="flex-grow-1 min-w-0"><span className="d-block fw-semibold text-break">{b.member.name}</span>
        <span className="d-block small"><Badge tone="tea">{fmtInt(b.member.points)} pts</Badge>{b.points > 0 && <> · +{fmtInt(b.points)} pts on this bill</>}</span></span>
        <Btn kind="link" c="p-0" onClick={clear}>Change</Btn></div>
    )
  }
  if (b.join) {
    return (
      <div className="qs-opt"><Tile icon="person-plus-fill" /><span className="flex-grow-1 min-w-0"><span className="d-block fw-semibold text-break">Joining as {b.join.name}</span>
        <span className="d-block small text-body-secondary">{feeText} {b.points > 0 ? `+${fmtInt(b.points)} pts on this bill.` : ''}</span></span>
        <Btn kind="link" c="p-0" onClick={clear}>Cancel</Btn></div>
    )
  }
  const err = b.errors.member_phone
  return (
    <div className="d-flex flex-column gap-2">
      <div className={`d-flex gap-2 ${err ? 'align-items-start' : 'align-items-end'}`}>
        <Field label="Member phone (optional)" value={phoneIn} onChange={setPhoneIn} ph="0123456789" type="tel" c="flex-grow-1" err={err} />
        <div style={err ? { paddingTop: 30 } : undefined}><Btn kind="outline-primary" dis={!phoneIn.trim()} onClick={check}>Check</Btn></div></div>
      {b.can_join && (
        <div className="card"><div className="card-body d-flex flex-column gap-2 p-3">
          <div className="fw-semibold">Join as a member</div>
          <div className="small text-body-secondary">{rate} {feeText}</div>
          <Field label={who === 'you' ? 'Your name' : "Customer's name"} value={joinName} onChange={setJoinName} />
          <Btn kind="outline-primary" dis={!joinName.trim()} onClick={onJoin}>{fee > 0 ? `Join (+${rm(b.join_fee)})` : 'Join for free'}</Btn>
        </div></div>
      )}
    </div>
  )
}
