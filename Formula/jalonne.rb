class Jalonne < Formula
  desc "Inspect Git submissions and resume local workspaces"
  homepage "https://github.com/Fallrod2/Jalonne"
  url "https://github.com/Fallrod2/Jalonne/releases/download/v0.5.0/jalonne-0.5.0-source.tar.gz"
  sha256 "ba3f140582c0a1666e7bf0543aa3e14ae0afb83d60b465e84bc1dcafbbee96b6"
  license "MIT"

  depends_on "git"

  def install
    system "make", "install", "PREFIX=#{prefix}"
  end

  test do
    assert_match version.to_s, shell_output("#{bin}/j --version")
    assert_match "JALONNE", shell_output("#{bin}/j --plain")
  end
end
