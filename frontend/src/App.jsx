import { lazy, Suspense } from 'react'
import { Navigate, Route, Routes, useLocation } from 'react-router-dom'
import { homePathFor, useAuth } from './auth/AuthContext'
import { NotAvailable, StaffData } from './layout/frames'
import Login from './pages/Login'
import Settings from './pages/owner/Settings'
import StaffAccounts from './pages/owner/StaffAccounts'
import Home from './pages/staff/Home'
import Kitchen from './pages/staff/Kitchen'
import Orders from './pages/staff/Orders'
import Inventory from './pages/owner/Inventory'
import QueueList from './pages/staff/QueueList'
import { DailySales, TransactionHistory } from './pages/owner/Reports'
import Vouchers from './pages/owner/Vouchers'
import TakePayment from './pages/staff/TakePayment'
import TransactionDetail, { TodayList } from './pages/staff/Transactions'
import { MemberDetail, MemberSearch } from './pages/staff/Members'
import TableGrid from './pages/staff/TableGrid'
import TablesQr from './pages/owner/TablesQr'
import MenuList from './pages/owner/MenuList'
import DishForm from './pages/owner/DishForm'
import CashierMenu from './pages/staff/CashierMenu'

// Customer pages are loaded separately so a phone on 4G downloads only what it needs (NFR-01).
const CustomerMenu = lazy(() => import('./pages/customer/CustomerMenu'))
const Cart = lazy(() => import('./pages/customer/Cart'))
const OrderStatus = lazy(() => import('./pages/customer/OrderStatus'))
const Pay = lazy(() => import('./pages/customer/Pay'))
const TableOrders = lazy(() => import('./pages/customer/TableOrders'))
const SandboxCheckout = lazy(() => import('./pages/customer/SandboxCheckout'))
const Receipt = lazy(() => import('./pages/customer/Receipt'))
const PaymentCheck = lazy(() => import('./pages/customer/PaymentCheck'))
const MyRecords = lazy(() => import('./pages/customer/MyRecords'))
const JoinQueue = lazy(() => import('./pages/customer/Queue').then((m) => ({ default: m.JoinQueue })))
const SplitStarted = lazy(() => import('./pages/customer/Split').then((m) => ({ default: m.SplitStarted })))
const SplitPage = lazy(() => import('./pages/customer/Split').then((m) => ({ default: m.SplitPage })))
const SplitReceipt = lazy(() => import('./pages/customer/Split').then((m) => ({ default: m.SplitReceipt })))
const MyTicket = lazy(() => import('./pages/customer/Queue').then((m) => ({ default: m.MyTicket })))

const OC = ['Owner', 'Cashier']

// Signed in and allowed? The backend checks the role on every request as well (NFR-09).
function Guard({ roles, children }) {
  const { staff, ready, signedOut } = useAuth()
  const loc = useLocation()
  if (!ready) return null
  if (!staff) return <Navigate to="/login" replace state={signedOut ? null : { from: loc.pathname }} />
  return roles.includes(staff.role) ? children : <NotAvailable />
}

function Root() {
  const { staff, ready } = useAuth()
  if (!ready) return null
  return <Navigate to={staff ? homePathFor(staff.role) : '/login'} replace />
}


export default function App() {
  return (
    <StaffData>
      <Suspense fallback={null}>
        <Routes>
          <Route path="/" element={<Root />} />
          <Route path="/login" element={<Login />} />
          <Route path="/t/:token" element={<CustomerMenu />} />
          <Route path="/t/:token/cart" element={<Cart />} />
          <Route path="/t/:token/order/:id" element={<OrderStatus />} />
          <Route path="/t/:token/orders" element={<TableOrders />} />
          <Route path="/t/:token/pay" element={<Pay />} />
          <Route path="/sandbox/checkout/:session" element={<SandboxCheckout />} />
          <Route path="/r/:token" element={<Receipt />} />
          <Route path="/payment-check/:ref" element={<PaymentCheck />} />
          <Route path="/my-orders" element={<MyRecords />} />
          <Route path="/r/:token/split/:split" element={<SplitStarted />} />
          <Route path="/s/:split" element={<SplitPage />} />
          <Route path="/sr/:ptoken" element={<SplitReceipt />} />
          <Route path="/q" element={<JoinQueue />} />
          <Route path="/q/:token" element={<MyTicket />} />

          <Route path="/home" element={<Guard roles={OC}><Home /></Guard>} />
          <Route path="/kitchen" element={<Guard roles={['Owner', 'Cashier', 'Kitchen']}><Kitchen /></Guard>} />
          <Route path="/owner/staff" element={<Guard roles={['Owner']}><StaffAccounts /></Guard>} />
          <Route path="/owner/settings" element={<Guard roles={['Owner']}><Settings /></Guard>} />
          <Route path="/tables" element={<Guard roles={OC}><TableGrid /></Guard>} />
          <Route path="/owner/tables" element={<Guard roles={OC}><TablesQr /></Guard>} />
          <Route path="/owner/menu" element={<Guard roles={['Owner']}><MenuList /></Guard>} />
          <Route path="/owner/menu/new" element={<Guard roles={['Owner']}><DishForm /></Guard>} />
          <Route path="/owner/menu/:id" element={<Guard roles={['Owner']}><DishForm /></Guard>} />
          <Route path="/menu" element={<Guard roles={OC}><CashierMenu /></Guard>} />

          <Route path="/orders" element={<Guard roles={OC}><Orders /></Guard>} />
          <Route path="/queue" element={<Guard roles={OC}><QueueList /></Guard>} />
          <Route path="/pay" element={<Guard roles={OC}><TakePayment /></Guard>} />
          <Route path="/pay/transactions" element={<Guard roles={OC}><TodayList /></Guard>} />
          <Route path="/pay/tx/:id" element={<Guard roles={OC}><TransactionDetail /></Guard>} />
          <Route path="/members" element={<Guard roles={OC}><MemberSearch /></Guard>} />
          <Route path="/members/:id" element={<Guard roles={OC}><MemberDetail /></Guard>} />
          <Route path="/owner/inventory" element={<Guard roles={['Owner']}><Inventory /></Guard>} />
          <Route path="/owner/vouchers" element={<Guard roles={['Owner']}><Vouchers /></Guard>} />
          <Route path="/owner/transactions" element={<Guard roles={['Owner']}><TransactionHistory /></Guard>} />
          <Route path="/owner/reports" element={<Guard roles={['Owner']}><DailySales /></Guard>} />

          <Route path="*" element={<Guard roles={OC}><NotAvailable /></Guard>} />
        </Routes>
      </Suspense>
    </StaffData>
  )
}
