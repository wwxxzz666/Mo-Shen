const app = getApp();

const MODE_LABELS = {
  quick: '灵感工坊',
  standard: '故事工坊',
  deep: '长篇工坊'
};

function formatDate(value) {
  if (!value) return '';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) {
    return String(value).slice(0, 16).replace('T', ' ');
  }
  const pad = n => String(n).padStart(2, '0');
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

Page({
  data: {
    stories: [],
    loading: false,
    error: ''
  },

  onLoad() {
    this.loadStories();
  },

  onShow() {
    this.loadStories();
  },

  onPullDownRefresh() {
    this.loadStories({ fromPullDown: true });
  },

  api(path, options = {}) {
    const currentApp = app || getApp();
    const baseUrl = currentApp && typeof currentApp.getBaseUrl === 'function'
      ? currentApp.getBaseUrl()
      : ((currentApp && currentApp.globalData && currentApp.globalData.baseUrl) || 'http://127.0.0.1:8000').replace(/\/+$/, '');
    return new Promise((resolve, reject) => {
      wx.request({
        url: `${baseUrl}${path}`,
        method: options.method || 'GET',
        data: options.data,
        header: { 'content-type': 'application/json' },
        timeout: 60000,
        success: res => {
          if (res.statusCode >= 200 && res.statusCode < 300) {
            resolve(res.data);
          } else {
            const err = new Error((res.data && res.data.error) || `请求失败 ${res.statusCode}`);
            err.statusCode = res.statusCode;
            reject(err);
          }
        },
        fail: err => reject(new Error((err && err.errMsg) || '网络连接失败，请检查后端服务'))
      });
    });
  },

  async loadStories(options = {}) {
    if (this._fetching) {
      if (options.fromPullDown) wx.stopPullDownRefresh();
      return;
    }
    this._fetching = true;
    this.setData({ loading: true, error: '' });
    try {
      const data = await this.api('/api/storyagents/stories');
      const rawList = Array.isArray(data) ? data : (data && Array.isArray(data.stories) ? data.stories : []);
      const stories = rawList.map(item => ({
        id: item.id,
        title: item.title || item.story_title || '未命名故事',
        prompt: item.prompt || '',
        genre: item.genre || '未分类',
        mode: item.mode || 'quick',
        modeLabel: MODE_LABELS[item.mode] || '故事工坊',
        authorStyle: item.author_style || '',
        chapters: Array.isArray(item.chapters) ? item.chapters.length : Number(item.chapters || 0),
        timeText: formatDate(item.updated_at || item.created_at)
      }));
      if (app && app.globalData) {
        app.globalData.stories = stories;
      }
      this.setData({ stories, loading: false, error: '' });
    } catch (error) {
      this.setData({
        loading: false,
        error: error.message || '加载创作历史失败，请稍后重试'
      });
    } finally {
      this._fetching = false;
      if (options.fromPullDown) {
        wx.stopPullDownRefresh();
      }
    }
  },

  refreshStories() {
    this.loadStories();
  },

  viewStory(e) {
    const id = e.currentTarget.dataset.id;
    if (!id) return;
    const story = this.data.stories.find(item => item.id === id);
    const title = (story && story.title) || '未命名故事';
    const genre = (story && story.genre) || '';
    const chapters = (story && story.chapters) || 0;
    wx.navigateTo({
      url: `/pages/manuscript/manuscript?id=${encodeURIComponent(id)}&title=${encodeURIComponent(title)}&genre=${encodeURIComponent(genre)}&chapters=${chapters}`
    });
  },

  deleteStory(e) {
    const id = e.currentTarget.dataset.id;
    const title = e.currentTarget.dataset.title || '这部作品';
    if (!id) return;
    wx.showModal({
      title: '删除创作记录',
      content: `确定要删除《${title}》吗？删除后无法恢复。`,
      confirmColor: '#b53b2c',
      confirmText: '删除',
      cancelText: '保留',
      success: async res => {
        if (!res.confirm) return;
        wx.showLoading({ title: '正在删除…', mask: true });
        try {
          await this.api(`/api/storyagents/stories/${encodeURIComponent(id)}`, { method: 'DELETE' });
          wx.hideLoading();
          wx.showToast({ title: '已删除', icon: 'success' });
          this.loadStories();
        } catch (error) {
          wx.hideLoading();
          wx.showToast({ title: error.message || '删除失败', icon: 'none' });
        }
      }
    });
  },

  goToCreate() {
    wx.switchTab({
      url: '/pages/index/index'
    });
  }
});
