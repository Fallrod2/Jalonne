class Jalonne < Formula
  desc "Inspect Git submissions and resume local workspaces"
  homepage "https://github.com/Fallrod2/Jalonne"
  url "https://github.com/Fallrod2/Jalonne/releases/download/v0.7.0/jalonne-0.7.0-source.tar.gz"
  sha256 "7b64773617fae5392655c938b3b0b0b1d0473c96faec977f0e8a86b363004c3f"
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
