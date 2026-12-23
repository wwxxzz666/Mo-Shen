/**
 * 成稿预览页面
 * 显示完整故事内容，支持复制和分享
 */

const app = getApp();

Page({
  data: {
    storyId: '',
    storyTitle: '未命名故事',
    genre: '',
    chapters: 0,
    manuscript: '',
    wordCount: 0,
    loading: false,
    error: ''
  },

  /**
   * 页面加载
   */
  onLoad(options = {}) {
    const initial = {};
    if (options.id) {
      initial.storyId = decodeURIComponent(options.id);
    }
    if (options.title) {
      initial.storyTitle = decodeURIComponent(options.title);
    }
    if (options.genre) {
      initial.genre = decodeURIComponent(options.genre);
    }
    if (options.chapters) {
      const parsed = parseInt(options.chapters, 10);
      if (!Number.isNaN(parsed)) {
        initial.chapters = parsed;
      }
    }
    if (Object.keys(initial).length > 0) {
      this.setData(initial);
    }

    this.loadManuscript();
  },

  api(path) {
    const currentApp = app || getApp();
    const baseUrl = currentApp && typeof currentApp.getBaseUrl === 'function'
      ? currentApp.getBaseUrl()
      : ((currentApp && currentApp.globalData && currentApp.globalData.baseUrl) || 'http://127.0.0.1:8000').replace(/\/+$/, '');
    return new Promise((resolve, reject) => {
      wx.request({
        url: `${baseUrl}${path}`,
        method: 'GET',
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
        fail: err => reject(new Error((err && err.errMsg) || '网络连接失败，无法加载成稿'))
      });
    });
  },

  /**
   * 加载成稿内容
   */
  async loadManuscript() {
    if (this.data.storyId) {
      this.setData({ loading: true, error: '' });
      try {
        const story = await this.api(`/api/storyagents/stories/${encodeURIComponent(this.data.storyId)}`);
        const manuscript = typeof story.final_manuscript === 'string' ? story.final_manuscript : '';
        const wordCount = manuscript.replace(/\s/g, '').length;
        const chapters = Array.isArray(story.chapters)
          ? story.chapters.length
          : (Number(story.chapters) || this.data.chapters || 0);
        if (manuscript) {
          wx.setStorageSync('current_manuscript', manuscript);
        }
        this.setData({
          storyTitle: story.story_title || story.title || this.data.storyTitle || '未命名故事',
          genre: story._genre || story.genre || this.data.genre || '',
          chapters,
          manuscript,
          wordCount,
          loading: false,
          error: ''
        });
      } catch (error) {
        this.setData({
          loading: false,
          error: error.message || '加载成稿失败，请稍后重试'
        });
      }
      return;
    }

    const savedManuscript = wx.getStorageSync('current_manuscript');
    const manuscript = typeof savedManuscript === 'string' ? savedManuscript : '';
    const wordCount = manuscript.replace(/\s/g, '').length;
    this.setData({
      manuscript,
      wordCount,
      loading: false,
      error: ''
    });
  },

  /**
   * 复制成稿
   */
  copyManuscript() {
    if (!this.data.manuscript || !this.data.manuscript.trim()) {
      wx.showToast({
        title: '暂无可复制的成稿内容',
        icon: 'none'
      });
      return;
    }
    wx.setClipboardData({
      data: this.data.manuscript,
      success: () => {
        wx.showToast({
          title: '已复制到剪贴板',
          icon: 'success'
        });
      }
    });
  },

  /**
   * 分享给朋友
   */
  shareManuscript() {
    wx.showShareMenu({
      withShareTicket: true,
      menus: ['shareAppMessage', 'shareTimeline']
    });
  },

  /**
   * 分享给朋友（右上角菜单）
   */
  onShareAppMessage() {
    const query = this.data.storyId
      ? `id=${encodeURIComponent(this.data.storyId)}&title=${encodeURIComponent(this.data.storyTitle)}`
      : `title=${encodeURIComponent(this.data.storyTitle)}`;
    return {
      title: `【${this.data.storyTitle}】- AI创作`,
      path: `/pages/manuscript/manuscript?${query}`,
      imageUrl: ''
    };
  },

  /**
   * 分享到朋友圈
   */
  onShareTimeline() {
    const query = this.data.storyId
      ? `id=${encodeURIComponent(this.data.storyId)}&title=${encodeURIComponent(this.data.storyTitle)}`
      : `title=${encodeURIComponent(this.data.storyTitle)}`;
    return {
      title: `【${this.data.storyTitle}】- 用AI创作的故事`,
      query
    };
  }
});
