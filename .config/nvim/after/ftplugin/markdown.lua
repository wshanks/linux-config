vim.keymap.set("n", "<Tab>", function()
    if vim.fn.foldclosed(".") ~= -1 then
        vim.cmd("MkdnUnfoldSection")
    else
        vim.cmd("MkdnFoldSection")
    end
end, {
    buffer = true,
    desc = "Toggle Markdown fold",
})

_G.MarkdownFoldText = function()
    return vim.fn.getline(vim.v.foldstart) .. "..."
end

vim.opt_local.foldtext = "v:lua.MarkdownFoldText()"
vim.opt_local.fillchars:append({ fold = " " })

vim.api.nvim_set_hl(0, "Folded", { link = "Normal" })
