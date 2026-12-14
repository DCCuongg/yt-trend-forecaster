import { Link } from 'react-router-dom'
import { EmptyState } from '../components/common/Loading'

export default function NotFoundPage() {
  return (
    <EmptyState
      title="Không tìm thấy trang"
      description="Đường dẫn không tồn tại hoặc đã bị xóa."
      action={<Link to="/reports" className="btn btn-primary btn-md">Về trang báo cáo</Link>}
    />
  )
}
