export function parseMysqlConnectionUrl(value) {
  let url
  try {
    url = new URL(String(value || '').trim())
  } catch {
    throw new Error('请输入有效的 MySQL 连接 URL。')
  }
  if (url.protocol === 'navicat:') {
    if (!['conn.mysql', 'conn.mariadb'].includes(url.hostname)) {
      throw new Error('目前只支持 Navicat 的 MySQL 或 MariaDB 连接 URI。')
    }
    const fields = url.searchParams
    if (fields.get('Conn.UseHTTP') === 'true' || fields.get('Conn.UseSSL') === 'true' ||
        fields.get('Conn.UseSocketFile') === 'true') {
      throw new Error('当前数据库工具暂不支持 Navicat URI 中的 HTTP、SSL 或 Socket 连接设置。')
    }
    const use_ssh = fields.get('Conn.UseSSH') === 'true'
    const host = fields.get('Conn.Host') || ''
    const user = fields.get('Conn.Username') || ''
    const port = Number(fields.get('Conn.Port') || 3306)
    const sshHost = fields.get('Conn.SSH.Host') || ''
    const sshUser = fields.get('Conn.SSH.Username') || ''
    const sshPort = Number(fields.get('Conn.SSH.Port') || 22)
    if (!host || !user || !Number.isInteger(port) || port < 1 || port > 65535 ||
        (use_ssh && (!sshHost || !sshUser || !Number.isInteger(sshPort) || sshPort < 1 || sshPort > 65535))) {
      throw new Error('Navicat URI 缺少数据库或 SSH 的主机、用户、端口。')
    }
    return {
      host, port, user, use_ssh,
      name: fields.get('Conn.Database') || fields.get('Conn.DefaultDatabase') || '',
      secret: fields.get('Conn.Password') || '',
      ...(use_ssh ? { ssh: { host: sshHost, user: sshUser, port: sshPort,
        auth_type: fields.get('Conn.SSH.AuthenticationMethod') === 'PublicKey' ? 'key' : '' } } : {}),
    }
  }
  if (!['mysql:', 'mariadb:'].includes(url.protocol)) {
    throw new Error('连接 URL 需要以 navicat://、mysql:// 或 mariadb:// 开头。')
  }
  if (url.search || url.hash) {
    throw new Error('连接 URL 的附加参数暂不支持自动导入，请使用主机、端口、库名和用户信息。')
  }
  let name, user, secret
  try {
    name = decodeURIComponent(url.pathname.slice(1))
    user = decodeURIComponent(url.username)
    secret = decodeURIComponent(url.password)
  } catch {
    throw new Error('连接 URL 中的用户名、密码或库名编码无效。')
  }
  if (!url.hostname || !name || !user || !Number.isInteger(Number(url.port || 3306)) ||
      Number(url.port || 3306) < 1 || Number(url.port || 3306) > 65535) {
    throw new Error('连接 URL 需要包含数据库主机、库名和用户名，以及有效端口。')
  }
  return {
    host: url.hostname.replace(/^\[|\]$/g, ''), port: Number(url.port || 3306),
    name, user, secret, use_ssh: false,
  }
}
