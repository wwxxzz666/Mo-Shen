/**
 * 墨神AI创作 - 小程序入口文件
 * 这是整个小程序的启动文件，会最先被执行
 */

App({
  // 全局数据（所有页面都能访问）
  globalData: {
    // API服务器地址（留空时默认使用本地后端）
    baseUrl: '',

    // 用户信息
    userInfo: null,

    // 故事列表（从后端 API 获取）
    stories: []
  },

  /**
   * 获取去除尾部斜杠的后端 API 根地址
   */
  getBaseUrl() {
    return (this.globalData.baseUrl || 'http://127.0.0.1:8000').replace(/\/+$/, '');
  },

  /**
   * 小程序启动时执行（只执行一次）
   */
  onLaunch() {
    console.log('墨神AI创作启动成功！');
  }
});
